from __future__ import annotations

import importlib
import re

import pytest
from rich.text import Text

from dungeory.characters.panel import caja_ajustada

CHARACTERS = (
    "architect",
    "gatekeeper",
    "scribe",
    "forgekeeper",
    "inquisitor",
    "oracle",
    "artificer",
    "examiner",
    "arbiter",
)
ANSI = re.compile(r"\x1b\[[0-9;]*m")


@pytest.mark.parametrize("name", CHARACTERS)
def test_character_contract(name: str) -> None:
    module = importlib.import_module(f"dungeory.characters.{name}")
    for attribute in ("COLS", "ROWS", "FPS", "PERIOD", "frame"):
        assert hasattr(module, attribute)
    lines = module.frame(1.234, cols=28, rows=9)
    assert len(lines) == 9
    assert lines == module.frame(1.234, cols=28, rows=9)
    assert any("\x1b[" in line for line in lines)
    for line in lines:
        assert len(ANSI.sub("", line)) == 28
        Text.from_ansi(line)


@pytest.mark.parametrize("name", CHARACTERS)
def test_character_tiny_size(name: str) -> None:
    module = importlib.import_module(f"dungeory.characters.{name}")
    lines = module.frame(0.0, cols=1, rows=1)
    assert len(lines) == 1
    assert len(ANSI.sub("", lines[0])) == 1


@pytest.mark.parametrize(
    ("w", "h"),
    [(160, 9), (25, 12), (20, 6), (40, 20), (4, 1), (4, 4)],
)
def test_fit_box_preserves_ratio_and_bounds(w: int, h: int) -> None:
    cols, rows = caja_ajustada(w, h, 54, 26)
    assert 1 <= cols <= w
    assert 1 <= rows <= h
    ratio = cols / rows
    natural = 54 / 26
    assert abs(ratio / natural - 1) <= 0.08
