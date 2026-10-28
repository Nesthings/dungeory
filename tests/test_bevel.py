from __future__ import annotations

from dungeory.bevel import render_frame


def test_bevel_is_active_brighter() -> None:
    inactive = render_frame(30, 10, active=False)
    active = render_frame(30, 10, active=True)
    assert inactive.plain.count("\n") == 9
    assert all(len(line) == 30 for line in active.plain.splitlines())
    inactive_styles = {str(span.style) for span in inactive.spans}
    active_styles = {str(span.style) for span in active.spans}
    assert "#c9c3b5 on #c9c3b5" in active_styles
    assert "#c9c3b5 on #c9c3b5" not in inactive_styles
    assert "#716e66 on #716e66" in inactive_styles


def test_bevel_has_no_box_drawing() -> None:
    text = render_frame(40, 12, active=True)
    for char in "╭╮╰╯│─└┌┐┘":
        assert char not in text.plain


def test_engraved_fallback_for_small_panels() -> None:
    text = render_frame(20, 6, active=True, engraved=True)
    assert len(text.plain.splitlines()) == 6
    assert all(len(line) == 20 for line in text.plain.splitlines())


def test_tiny_frame_does_not_crash() -> None:
    text = render_frame(1, 1, active=True)
    assert text.plain
