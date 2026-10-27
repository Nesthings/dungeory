from __future__ import annotations

import pytest

from dungeory.errors import TransitionError
from dungeory.state import SessionState, Stage


def make_state(max_iterations: int = 3) -> SessionState:
    return SessionState.new(session_id="s1", project="demo", max_iterations=max_iterations)


def walk_to_review(state: SessionState) -> None:
    for stage in (
        Stage.SPEC_DRAFTED,
        Stage.SPEC_APPROVED,
        Stage.BUILDING,
        Stage.CI_RUNNING,
        Stage.REVIEWING,
    ):
        state.transition(stage)


def test_happy_path() -> None:
    state = make_state()
    walk_to_review(state)
    state.transition(Stage.APPROVED)
    state.transition(Stage.PR_OPENED)
    state.transition(Stage.DONE)
    assert state.stage is Stage.DONE
    assert state.is_terminal
    assert state.iteration == 0


def test_rework_increments_iteration() -> None:
    state = make_state()
    walk_to_review(state)
    state.transition(Stage.REWORKING)
    assert state.iteration == 1
    state.transition(Stage.BUILDING)
    state.transition(Stage.CI_RUNNING)
    state.transition(Stage.REVIEWING)
    state.transition(Stage.REWORKING)
    assert state.iteration == 2


def test_iteration_limit_is_enforced() -> None:
    state = make_state(max_iterations=1)
    walk_to_review(state)
    state.transition(Stage.REWORKING)
    state.transition(Stage.BUILDING)
    state.transition(Stage.CI_RUNNING)
    state.transition(Stage.REVIEWING)
    with pytest.raises(TransitionError, match="iteration limit"):
        state.transition(Stage.REWORKING)


def test_illegal_transition() -> None:
    state = make_state()
    with pytest.raises(TransitionError, match="cannot transition"):
        state.transition(Stage.APPROVED)


@pytest.mark.parametrize(
    "target",
    [Stage.SPEC_DRAFTED, Stage.SPEC_APPROVED, Stage.BUILDING, Stage.REVIEWING],
)
def test_resume_from_blocked(target: Stage) -> None:
    state = make_state()
    state.transition(Stage.BLOCKED_HUMAN, reason="needs human")
    assert state.blocked_reason == "needs human"
    state.resume_to(target)
    assert state.stage is target
    assert state.blocked_reason is None


def test_resume_requires_resumable_stage() -> None:
    state = make_state()
    with pytest.raises(TransitionError, match="not resumable"):
        state.resume_to(Stage.SPEC_DRAFTED)


def test_resume_rejects_terminal_target() -> None:
    state = make_state()
    state.transition(Stage.BLOCKED_HUMAN)
    with pytest.raises(TransitionError, match="cannot resume"):
        state.resume_to(Stage.DONE)


def test_blocked_reason_cleared_on_success() -> None:
    state = make_state()
    state.transition(Stage.BLOCKED_HUMAN, reason="manual gate")
    state.resume_to(Stage.SPEC_DRAFTED)
    state.transition(Stage.SPEC_APPROVED)
    assert state.blocked_reason is None
