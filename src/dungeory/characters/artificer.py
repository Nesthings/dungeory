from __future__ import annotations

import math

from ._base import BONE, COLS, FPS, PERIOD, RGB, ROWS, STEEL, STONE, ramp
from ._base import frame as _render_frame

NAME = "THE ARTIFICER"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    mask = ((x + 0.01 * math.sin(0.9 * t)) / 0.235) ** 2 + ((y + 0.46) / 0.285) ** 2 < 1
    if mask:
        if abs(x) < 0.020 or abs((y + 0.46) * 0.8) < 0.020:
            return ramp(STONE, 0.14)
        quad = (1 if x >= 0 else -1) + (2 if y >= -0.46 else 0)
        values = (0.22, 1.00, 0.50, 0.82)
        value = values[quad % 4] + 0.05 * math.sin(0.9 * t + quad)
        if abs(x) < 0.09 and abs(y + 0.46) < 0.06:
            return BONE if abs(x) > 0.055 or abs(y + 0.46) > 0.04 else None
        return ramp(STONE, value)
    for side in (-1, 1):
        if math.hypot(x - 0.47 * side, y + 0.05) < 0.075 and not math.hypot(
            x - 0.47 * side, y + 0.05
        ) < 0.045:
            return STEEL
    if 0.18 < x < 0.52 and -0.20 < y < -0.04:
        return ramp(STONE, 0.72)
    if 0.18 < x < 0.45 and -0.02 < y < 0.12:
        return ramp(STONE, 0.42)
    if math.hypot(x - 0.35, y - 0.25) < 0.08:
        return STEEL
    if math.hypot(x + 0.42, y + 0.35) < 0.07:
        return STEEL
    if abs(x + 0.36) < 0.012 and -0.60 < y < -0.12:
        return BONE
    if abs(y + 0.28 - 0.25 * (x + 0.36)) < 0.018 and -0.60 < x < -0.12:
        return BONE
    for side in (-1, 1):
        for offset in (-0.24, 0.24):
            if abs(x - (0.66 * side)) < 0.13 and abs(y - (0.28 + offset)) < 0.09:
                return ramp(STONE, 0.35)
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
