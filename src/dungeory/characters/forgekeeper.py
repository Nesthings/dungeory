from __future__ import annotations

import math

from ._base import COLS, FPS, INK, ORANGE, PERIOD, RGB, ROWS, STONE, ramp
from ._base import frame as _render_frame

NAME = "THE FORGEKEEPER"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    glow = math.hypot(x / 0.74, (y + 0.10) / 0.70) < 1
    if glow:
        if abs(x) < 0.30 and -0.72 < y < 0.42:
            return None
        if abs(x) < 0.58 + 0.12 * (y + 0.1) and -0.30 < y < 0.72:
            edge = abs(abs(x) - (0.58 + 0.12 * (y + 0.1))) < 0.045
            return ramp(ORANGE, 0.95 if edge else 0.10)
        if math.hypot(x, y + 0.55) < 0.20:
            return ramp(ORANGE, 0.10 + 0.06 * math.sin(0.9 * t))
        return ramp(ORANGE, 0.18 + 0.05 * math.sin(0.9 * t))
    if -0.20 < y < 0.45 and abs(x) < 0.34:
        return INK
    if 0.36 < y < 0.52 and -0.15 < x < 0.62:
        face = ramp(STONE, 0.9) if abs(y - 0.40) < 0.04 else ramp(STONE, 0.28)
        return face
    if 0.52 < y < 0.64 and abs(x - 0.30) < 0.20:
        return ramp(STONE, 0.22)
    if 0.64 < y < 0.93 and abs(x - 0.30) < 0.10:
        return ramp(STONE, 0.18)
    if 0.34 < y < 0.40 and -0.05 < x < 0.55 and abs(x - 0.25) < 0.28:
        return ramp(ORANGE, 0.98)
    hammer = x > 0.28 and -0.58 < y < -0.10 and abs(x - (0.42 + 0.25 * (y + 0.58))) < 0.035
    if hammer:
        return STONE[0]
    if 0.36 < x < 0.56 and -0.20 < y < -0.10:
        return STONE[1]
    for k in range(10):
        px = 0.55 + 0.12 * math.sin(t * (0.6 + k * 0.03) + k * 2.1)
        py = 0.42 - ((t * (0.18 + k * 0.012) + k * 0.17) % 1) * 0.95
        if math.hypot(x - px, y - py) < 0.016:
            return ramp(ORANGE, 0.75)
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
