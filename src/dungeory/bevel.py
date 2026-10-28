from __future__ import annotations

from rich.text import Text

RGB = tuple[int, int, int]

BACKGROUND: RGB = (5, 7, 6)
LIGHT: RGB = (201, 195, 181)
DARK: RGB = (46, 50, 44)
GAP: RGB = (5, 7, 6)
CORNER: RGB = (237, 230, 214)


def _mix(color: RGB, other: RGB, amount: float) -> RGB:
    return (
        round(color[0] + (other[0] - color[0]) * amount),
        round(color[1] + (other[1] - color[1]) * amount),
        round(color[2] + (other[2] - color[2]) * amount),
    )


def _scaled(color: RGB, active: bool) -> RGB:
    return color if active else _mix(BACKGROUND, color, 0.55)


def _hex(color: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


def _side_light(x: float, y: float) -> float:
    if abs(y) >= abs(x):
        return -y
    return -x


def _sample(x: float, y: float, active: bool) -> RGB | None:
    b = max(abs(x), abs(y))
    if abs(x) > 0.870 and abs(y) > 0.870:
        return _scaled(CORNER, active)
    if b > 0.945:
        light = _side_light(x, y)
        return _scaled(LIGHT if light > 0 else DARK, active)
    if b > 0.900:
        return _scaled(GAP, active)
    if b > 0.870:
        light = _side_light(x, y)
        return _scaled(DARK if light > 0 else LIGHT, active)
    return None


def _engraved_sample(x: float, y: float, active: bool) -> RGB | None:
    b = max(abs(x), abs(y))
    if b <= 0.905:
        return None
    if abs(x) > 0.905 and abs(y) > 0.905:
        return _scaled(CORNER, active)
    light = _side_light(x, y)
    return _scaled(LIGHT if light > 0 else DARK, active)


def _cell(text: Text, top: RGB | None, bottom: RGB | None) -> None:
    if top is None and bottom is None:
        text.append(" ", style=f"on {_hex(BACKGROUND)}")
        return
    fg = top if top is not None else BACKGROUND
    bg = bottom if bottom is not None else BACKGROUND
    text.append("▀", style=f"{_hex(fg)} on {_hex(bg)}")


def render_frame(
    width: int,
    height: int,
    *,
    active: bool = False,
    engraved: bool = False,
) -> Text:
    width = max(1, width)
    height = max(1, height)
    canvas = Text(no_wrap=True, overflow="crop")
    for row in range(height):
        if row:
            canvas.append("\n")
        for column in range(width):
            x = -1.0 + 2.0 * (column + 0.5) / width
            if engraved:
                y = -1.0 + 2.0 * (row + 0.5) / height
                color = _engraved_sample(x, y, active)
                _cell(canvas, color, color)
                continue
            top_y = -1.0 + 2.0 * (row * 2 + 0.5) / (height * 2)
            bottom_y = -1.0 + 2.0 * (row * 2 + 1.5) / (height * 2)
            _cell(
                canvas,
                _sample(x, top_y, active),
                _sample(x, bottom_y, active),
            )
    return canvas
