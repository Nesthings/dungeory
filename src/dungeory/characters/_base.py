from __future__ import annotations

import math
from collections.abc import Callable

RGB = tuple[int, int, int]
Sampler = Callable[[float, float, float], RGB | None]

COLS = 54
ROWS = 26
FPS = 12
PERIOD = 2 * math.pi

GREEN: tuple[RGB, ...] = (
    (8, 26, 18),
    (26, 70, 48),
    (54, 120, 80),
    (112, 178, 120),
    (180, 226, 170),
)
ORANGE: tuple[RGB, ...] = (
    (72, 28, 8),
    (158, 70, 18),
    (216, 118, 32),
    (244, 160, 60),
    (255, 212, 138),
)
STONE: tuple[RGB, ...] = ((46, 50, 44), (98, 104, 90), (148, 154, 132))
INK: RGB = (5, 7, 6)
BONE: RGB = (200, 194, 180)
STEEL: RGB = (150, 160, 168)
VIOLET: RGB = (170, 140, 255)
COLD: RGB = (140, 180, 205)
AMBER: RGB = (240, 170, 50)
PARCHMENT: RGB = (232, 222, 190)
INDIGO: RGB = (34, 27, 58)


def mix(a: RGB, b: RGB, amount: float) -> RGB:
    amount = max(0.0, min(1.0, amount))
    return (
        int(a[0] + (b[0] - a[0]) * amount),
        int(a[1] + (b[1] - a[1]) * amount),
        int(a[2] + (b[2] - a[2]) * amount),
    )


def shade(color: RGB, value: float) -> RGB:
    return mix(INK, color, value)


def ramp(stops: tuple[RGB, ...], value: float) -> RGB:
    value = max(0.0, min(1.0, value))
    pos = value * (len(stops) - 1)
    index = min(int(pos), len(stops) - 2)
    return mix(stops[index], stops[index + 1], pos - index)


def ellipse(x: float, y: float, cx: float, cy: float, rx: float, ry: float) -> bool:
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0


def ring(x: float, y: float, r: float, width: float) -> bool:
    return abs(math.hypot(x, y) - r) <= width


def line(x: float, y: float, x1: float, y1: float, x2: float, y2: float, width: float) -> bool:
    dx, dy = x2 - x1, y2 - y1
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return math.hypot(x - x1, y - y1) <= width
    t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length2))
    return math.hypot(x - (x1 + t * dx), y - (y1 + t * dy)) <= width


def box(x: float, y: float, x1: float, y1: float, x2: float, y2: float) -> bool:
    return x1 <= x <= x2 and y1 <= y <= y2


def fit_box(w: int, h: int, nat_cols: int, nat_rows: int) -> tuple[int, int]:
    """Largest box of w x h with the character's cell ratio, centered by caller."""
    if w <= 0 or h <= 0:
        return 0, 0
    if w / h > nat_cols / nat_rows:
        rows = h
        cols = max(1, round(h * nat_cols / nat_rows))
    else:
        cols = w
        rows = max(1, round(w * nat_rows / nat_cols))
    return min(cols, w), min(rows, h)


def frame(sample: Sampler, t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    cols = max(1, cols)
    rows = max(1, rows)
    lines: list[str] = []
    for row in range(rows):
        cells: list[str] = []
        for column in range(cols):
            x = -1.0 + 2.0 * (column + 0.5) / cols
            y_top = -1.0 + 2.0 * (row * 2 + 0.5) / (rows * 2)
            y_bottom = -1.0 + 2.0 * (row * 2 + 1.5) / (rows * 2)
            top = sample(x, y_top, t)
            bottom = sample(x, y_bottom, t)
            if top is None and bottom is None:
                cells.append("\x1b[0m ")
                continue
            fg = top or INK
            bg = bottom or INK
            cells.append(
                f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m"
                f"\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m▀\x1b[0m"
            )
        lines.append("".join(cells))
    return lines
