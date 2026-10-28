from __future__ import annotations

import math

from ._base import (
    AMBER,
    COLD,
    COLS,
    FPS,
    PERIOD,
    RGB,
    ROWS,
    STONE,
    ramp,
)
from ._base import (
    frame as _render_frame,
)

NAME = "THE GATEKEEPER"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    ax = abs(x)
    arch = (
        (0.33 < ax < 0.45 and -0.52 < y < 0.74)
        or (ax < 0.45 and -0.58 < y < -0.46)
        or ((x / 0.45) ** 2 + ((y + 0.46) / 0.12) ** 2 < 1 and y < -0.46)
    )
    if arch:
        joint = math.sin((y + 1) * 18) > 0.83
        return STONE[0] if joint else STONE[2]
    if 0.74 < y < 0.88 and ax < 0.52:
        return STONE[2]
    if -0.75 < y < 0.74 and ax < 0.34:
        shimmer = 0.5 + 0.5 * math.sin(1.6 * t - 0.8)
        if y > 0.58:
            return ramp(((18, 40, 46), (52, 112, 126), COLD), 0.40 + 0.25 * shimmer)
        eye_open = 0.15
        phase = t % PERIOD
        if 0.26 < phase < 0.33 or 0.62 < phase < 0.70:
            eye_open = 0.035
        elif 0.84 < phase < 0.91:
            eye_open = 0.11
        eye = ((x - 0.06 * math.sin(2.2 * t)) / 0.24) ** 2 + (
            (y + 0.20) / eye_open
        ) ** 2 < 1
        if eye:
            return AMBER
        return None
    for k in range(7):
        if abs(y - (-0.28 + 0.13 * k)) < 0.018 and -0.46 < x < -0.41:
            glow = math.sin(1.6 * t + k) > 0.2
            return COLD if glow else STONE[1]
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
