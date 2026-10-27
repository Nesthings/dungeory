from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from dungeory.errors import TransitionError


def utcnow() -> datetime:
    return datetime.now(UTC)


class Stage(StrEnum):
    RECEIVED = "received"
    SPEC_DRAFTED = "spec_drafted"
    SPEC_APPROVED = "spec_approved"
    BUILDING = "building"
    CI_RUNNING = "ci_running"
    REVIEWING = "reviewing"
    REWORKING = "reworking"
    APPROVED = "approved"
    PR_OPENED = "pr_opened"
    DONE = "done"
    BLOCKED_HUMAN = "blocked_human"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


ACTIVE_STAGES = frozenset(
    {
        Stage.SPEC_DRAFTED,
        Stage.SPEC_APPROVED,
        Stage.BUILDING,
        Stage.CI_RUNNING,
        Stage.REVIEWING,
        Stage.REWORKING,
        Stage.APPROVED,
        Stage.PR_OPENED,
    }
)

RESUMABLE_STAGES = frozenset({Stage.BLOCKED_HUMAN, Stage.INTERRUPTED, Stage.FAILED})

RESUME_TARGETS = frozenset(
    {
        Stage.SPEC_DRAFTED,
        Stage.SPEC_APPROVED,
        Stage.BUILDING,
        Stage.CI_RUNNING,
        Stage.REVIEWING,
        Stage.REWORKING,
        Stage.APPROVED,
        Stage.PR_OPENED,
    }
)

FAILURE_STAGES = frozenset({Stage.BLOCKED_HUMAN, Stage.FAILED, Stage.INTERRUPTED})

TRANSITIONS: dict[Stage, frozenset[Stage]] = {
    Stage.RECEIVED: frozenset({Stage.SPEC_DRAFTED, *FAILURE_STAGES}),
    Stage.SPEC_DRAFTED: frozenset({Stage.SPEC_APPROVED, *FAILURE_STAGES}),
    Stage.SPEC_APPROVED: frozenset({Stage.BUILDING, *FAILURE_STAGES}),
    Stage.BUILDING: frozenset({Stage.CI_RUNNING, *FAILURE_STAGES}),
    Stage.CI_RUNNING: frozenset({Stage.REVIEWING, Stage.REWORKING, *FAILURE_STAGES}),
    Stage.REVIEWING: frozenset({Stage.APPROVED, Stage.REWORKING, *FAILURE_STAGES}),
    Stage.REWORKING: frozenset({Stage.BUILDING, *FAILURE_STAGES}),
    Stage.APPROVED: frozenset({Stage.PR_OPENED, *FAILURE_STAGES}),
    Stage.PR_OPENED: frozenset({Stage.DONE, Stage.FAILED, Stage.BLOCKED_HUMAN}),
    Stage.DONE: frozenset(),
    Stage.BLOCKED_HUMAN: frozenset(RESUME_TARGETS),
    Stage.FAILED: frozenset(RESUME_TARGETS),
    Stage.INTERRUPTED: frozenset(RESUME_TARGETS),
}


class SessionState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    project: str = Field(min_length=1)
    stage: Stage = Stage.RECEIVED
    iteration: int = Field(default=0, ge=0)
    max_iterations: int = Field(default=3, ge=1)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    branch: str | None = None
    feature_id: str | None = None
    brain_commit: str | None = None
    brain_version: str | None = None
    blocked_reason: str | None = None
    approved_features: list[str] = Field(default_factory=list)
    pr_url: str | None = None
    pr_number: int | None = None
    pr_draft: bool = False
    pr_head: str | None = None
    pr_state: str | None = None
    review_verdict: Literal["pass", "fail"] | None = None
    human_required: bool | None = None
    schema_version: Literal[1] = 1

    @classmethod
    def new(
        cls,
        *,
        session_id: str,
        project: str,
        max_iterations: int,
    ) -> SessionState:
        return cls(
            session_id=session_id,
            project=project,
            max_iterations=max_iterations,
        )

    @property
    def is_terminal(self) -> bool:
        return self.stage is Stage.DONE

    @property
    def allowed_next(self) -> frozenset[Stage]:
        return TRANSITIONS[self.stage]

    def transition(self, target: Stage, *, reason: str | None = None) -> None:
        if target not in TRANSITIONS[self.stage]:
            raise TransitionError(f"cannot transition {self.stage.value} -> {target.value}")
        if target is Stage.REWORKING:
            if self.iteration >= self.max_iterations:
                raise TransitionError(
                    f"iteration limit reached ({self.iteration}/{self.max_iterations})"
                )
            self.iteration += 1
        self.stage = target
        self.blocked_reason = reason if target in FAILURE_STAGES else None
        self.updated_at = utcnow()

    def resume_to(self, target: Stage) -> None:
        if self.stage not in RESUMABLE_STAGES:
            raise TransitionError(f"session is not resumable from {self.stage.value}")
        if target not in RESUME_TARGETS:
            raise TransitionError(f"cannot resume to {target.value}")
        self.stage = target
        self.blocked_reason = None
        self.updated_at = utcnow()
