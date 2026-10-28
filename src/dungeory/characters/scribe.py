from __future__ import annotations

import math

from ._base import (
    AMBER,
    BONE,
    COLS,
    FPS,
    PARCHMENT,
    PERIOD,
    RGB,
    ROWS,
    VIOLET,
    mix,
    shade,
)
from ._base import (
    frame as _render_frame,
)

NAME = "THE SCRIBE"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    hood = ((x + 0.02) / 0.30) ** 2 + ((y + 0.56) / 0.31) ** 2 < 1
    if hood:
        if ((x + 0.02) / 0.185) ** 2 + ((y + 0.56) / 0.195) ** 2 < 1:
            eye = (
                (abs(x + 0.09) < 0.026
                and abs(y + 0.55) < 0.020)
                or (abs(x - 0.07) < 0.026
                and abs(y + 0.55) < 0.020)
            )
            if eye:
                return shade(VIOLET, 0.65 + 0.25 * math.sin(3.1 * t))
            return None
        edge = ((x + 0.02) / 0.30) ** 2 + ((y + 0.56) / 0.31) ** 2 > 0.72
        return mix((26, 22, 44), (120, 104, 180), 0.55 if edge else 0.25)
    if -0.24 < y < 0.68 and abs(x) < 0.58 + 0.16 * (y + 0.24):
        fold = math.sin(x * 18 + 0.8 * t) > 0.35
        return mix((20, 16, 36), (78, 66, 118), 0.24 if fold else 0.38)
    if 0.30 < y < 0.52 and 0.10 < x < 0.99:
        return PARCHMENT if math.sin(y * 90) > 0.1 else shade(PARCHMENT, 0.72)
    if abs(x - 0.74) < 0.035 and -0.18 < y < 0.16:
        return shade(AMBER, 0.85 + 0.15 * math.sin(12 * t))
    if 0.62 < y < 0.72 and 0.35 < x < 0.85:
        return (42, 32, 30)
    if -0.30 < y < 0.22 and abs(x - (0.30 + 0.22 * (y + 0.3))) < 0.018:
        return BONE
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
