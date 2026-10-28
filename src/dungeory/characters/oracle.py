from __future__ import annotations

import math

from ._base import BONE, COLS, FPS, PERIOD, RGB, ROWS, STEEL, STONE, ramp, shade
from ._base import frame as _render_frame

NAME = "THE ORACLE"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    hood = ((x + 0.02) / 0.205) ** 2 + ((y + 0.56) / 0.245) ** 2 < 1
    if hood:
        if ((x + 0.02) / 0.16) ** 2 + ((y + 0.56) / 0.19) ** 2 < 1:
            phase = (t % PERIOD) / PERIOD
            eye_open = 0.078 if phase < 0.73 else 0.025
            eye = ((x + 0.02) / 0.11) ** 2 + ((y + 0.56) / eye_open) ** 2 < 1
            if eye:
                pupil = abs(x + 0.02) < 0.034 and abs(y + 0.56) < 0.038
                return None if pupil else BONE
            return None
        return ramp(STONE, 0.30)
    if -0.36 < y < -0.04 and abs(x) < 0.45:
        return ramp(STONE, 0.32)
    if -0.04 < y < 0.64 and abs(x) < 0.24 + 0.20 * (y + 0.04):
        return ramp(STONE, 0.28)
    if abs(math.hypot(x, y + 0.34) - 0.345) < 0.016 and not (
        -2.65 < math.atan2(y + 0.34, x) < -2.25
        or 2.25 < math.atan2(y + 0.34, x) < 2.65
    ):
        return shade(BONE, 0.78 + 0.10 * math.sin(1.3 * t))
    if abs(y + 0.06) < 0.012 and abs(x) < 0.53:
        return BONE
    for side in (-1, 1):
        if math.hypot(x - 0.52 * side, y - 0.02 + 0.07 * math.sin(0.75 * t)) < 0.064:
            return BONE
        if abs(x - 0.46 * side) < 0.008 and -0.08 < y < 0.12:
            return STEEL
        if math.hypot(x - 0.46 * side, y - 0.13) < 0.05 and y > 0.08:
            return STEEL
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
