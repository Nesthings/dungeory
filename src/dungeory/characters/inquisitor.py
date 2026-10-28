from __future__ import annotations

import math

from ._base import BONE, COLD, COLS, FPS, PERIOD, RGB, ROWS, STONE, ramp, shade
from ._base import frame as _render_frame

NAME = "THE INQUISITOR"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    hood = ((x + 0.06) / 0.215) ** 2 + ((y + 0.60) / 0.255) ** 2 < 1
    if hood:
        if ((x + 0.06) / 0.15) ** 2 + ((y + 0.60) / 0.18) ** 2 < 1:
            left_eye = abs(x + 0.12) < 0.025 and abs(y + 0.58) < 0.018
            right_eye = abs(x) < 0.025 and abs(y + 0.58) < 0.018
            if left_eye or right_eye:
                return shade(COLD, 0.65 + 0.25 * math.sin(2.3 * t))
            return None
        return ramp(STONE, 0.35)
    if -0.34 < y < -0.02 and abs(x) < 0.48:
        return ramp(STONE, 0.30)
    if -0.02 < y < 0.72 and abs(x) < 0.30 + 0.40 * (y + 0.02):
        fold = math.sin(x * 24) > 0.4
        return ramp(STONE, 0.24 if fold else 0.38)
    if abs(x + 0.60) < 0.022 and -0.55 < y < 0.55:
        return BONE
    if math.hypot(x - 0.40, y + 0.03) < 0.06:
        return BONE
    if 0.12 < x < 0.28 and 0.03 < y < 0.20:
        return shade(COLD, 0.80 + 0.14 * math.sin(9 * t) + 0.06 * math.sin(23 * t))
    if math.hypot(x - 0.12, y - 0.30) < 0.10:
        return None
    if abs(x - 0.12) < 0.015 and 0.30 < y < 0.58:
        return BONE
    if -0.10 < x < 0.10 and 0.52 < y < 0.58:
        return BONE
    radius = 0.06 + (t % PERIOD) * 0.22
    if (t % PERIOD) < 3.4 and abs(math.hypot(x, y) - radius) < 0.018:
        return shade(COLD, 0.65)
    for k in range(14):
        px = 0.85 * math.sin(t * (0.15 + k * 0.01) + k * 1.7)
        py = 0.8 * math.cos(t * 0.12 + k * 2.3)
        if math.hypot(x - px, y - py) < 0.014:
            return STONE[1]
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
