from __future__ import annotations

import math

from ._base import COLS, FPS, GREEN, ORANGE, PERIOD, RGB, ROWS, STONE, ramp
from ._base import frame as _render_frame

NAME = "THE ARCHITECT"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]


def sample(x: float, y: float, t: float) -> RGB | None:
    r = math.hypot(x, y)
    theta = math.atan2(y, x)

    if r > 0.99 and y < 0.15:
        for k in range(7):
            a = -math.pi + k * math.pi / 6
            if math.hypot(x - 1.06 * math.cos(a), y - 1.06 * math.sin(a)) < 0.07:
                return STONE[2]
    if 0.80 < r < 1.00 and y < 0.62:
        angle = math.atan2(y, x)
        joint = math.sin(angle * 18 + 0.4) > 0.82
        return STONE[0] if joint else STONE[2]

    if ((x + 0.285) / 0.615) ** 2 + (y / 0.615) ** 2 < 1 and abs(x) > 0.026 and y < 0.72:
        groove = math.sin(r * 17 + 1.6 * math.sin(3 * theta + 0.6)) * math.sin(
            r * 5.5 + 2.2 * theta
        )
        pulse = 0.5 + 0.5 * math.sin(1.7 * t - 2.4 * x)
        if groove < -0.55:
            return ramp(GREEN, 0.18 + 0.1 * pulse)
        if groove > 0.55:
            return ramp(GREEN, 0.88)
        return ramp(GREEN, 0.58 + 0.12 * pulse)
    if ((x - 0.285) / 0.615) ** 2 + (y / 0.615) ** 2 < 1 and abs(x) > 0.026 and y < 0.72:
        groove = math.sin(r * 17 + 1.6 * math.sin(3 * theta + 0.6)) * math.sin(
            r * 5.5 + 2.2 * theta
        )
        pulse = 0.5 + 0.5 * math.sin(1.7 * t + 2.4 * x)
        if groove < -0.55:
            return ramp(GREEN, 0.18 + 0.1 * pulse)
        if groove > 0.55:
            return ramp(GREEN, 0.88)
        return ramp(GREEN, 0.58 + 0.12 * pulse)
    if 0.55 < y < 0.86 and abs(x) < 0.22:
        return ramp(GREEN, 0.55)

    rune = (t * 0.8) % (2 * math.pi)
    for k in range(6):
        angle = k * math.pi / 3
        if (
            0.60 < r < 0.84
            and abs(math.atan2(math.sin(theta - angle), math.cos(theta - angle))) < 0.055
            and math.sin(5 * t + 1.7 * k) > -0.2
        ):
            return ramp(ORANGE, 0.86)
    if abs(math.atan2(math.sin(theta - rune), math.cos(theta - rune))) < 0.09 and 0.78 < r < 0.92:
        return ramp(ORANGE, 1.0)
    for k in range(34):
        phase = k * 2.399
        px = 0.9 * math.sin(t + phase)
        py = 0.9 * math.cos(0.8 * t + phase * 1.7)
        if math.hypot(x - px, y - py) < 0.018:
            return ramp(ORANGE, 0.45)
    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _render_frame(sample, t, cols, rows)
