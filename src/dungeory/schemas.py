from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Severity = Literal["low", "medium", "high", "critical"]
Source = Literal["cli", "telegram", "github", "sentry"]


def utcnow() -> datetime:
    return datetime.now(UTC)


class Feature(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^F-\d{3}$")
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    acceptance_tests: list[str] = Field(min_length=1)
    paths: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)

    @field_validator("acceptance_tests")
    @classmethod
    def _non_empty_tests(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values if value.strip()]
        if not cleaned:
            raise ValueError("at least one acceptance test is required")
        return cleaned


class FeatureList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    features: list[Feature] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> FeatureList:
        ids = [feature.id for feature in self.features]
        if len(ids) != len(set(ids)):
            raise ValueError("feature ids must be unique")
        known = set(ids)
        unknown = {
            dependency
            for feature in self.features
            for dependency in feature.depends_on
            if dependency not in known
        }
        if unknown:
            raise ValueError(f"unknown feature dependencies: {sorted(unknown)}")
        return self

    def ids(self) -> list[str]:
        return [feature.id for feature in self.features]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feature_id: str = Field(pattern=r"^F-\d{3}$")
    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    acceptance_tests: list[str] = Field(min_length=1)
    paths: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity
    file: str = Field(min_length=1)
    line: int | None = Field(default=None, ge=1)
    message: str = Field(min_length=1)
    rule: str | None = None


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = Field(min_length=1)
    iteration: int = Field(default=0, ge=0)
    verdict: Literal["pass", "fail"]
    findings: list[Finding] = Field(default_factory=list)
    summary: str = ""

    @property
    def blocking_findings(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.severity in {"high", "critical"}]

    @model_validator(mode="after")
    def _fail_requires_blocking(self) -> Review:
        if self.verdict == "fail" and not self.blocking_findings:
            raise ValueError("a failing review requires at least one high or critical finding")
        return self


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool
    iteration: int = Field(ge=0)
    blocking_findings: list[Finding] = Field(default_factory=list)
    next_action: Literal["approve", "rework", "escalate"]

    @classmethod
    def from_reviews(
        cls,
        reviews: list[Review],
        *,
        iteration: int,
        max_iterations: int,
    ) -> Verdict:
        blocking = [
            finding for review in reviews for finding in review.blocking_findings
        ]
        failed = any(review.verdict == "fail" for review in reviews) or bool(blocking)
        if not failed:
            return cls(
                approved=True,
                iteration=iteration,
                blocking_findings=[],
                next_action="approve",
            )
        next_action: Literal["rework", "escalate"] = (
            "escalate" if iteration >= max_iterations else "rework"
        )
        return cls(
            approved=False,
            iteration=iteration,
            blocking_findings=blocking,
            next_action=next_action,
        )


class RunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = Field(min_length=1)
    exit_code: int
    duration_s: float = Field(ge=0)
    events: list[dict[str, Any]] = Field(default_factory=list)
    stderr: str = ""
    artifacts: list[str] = Field(default_factory=list)
    text: str | None = None
    provider: str | None = None
    model: str | None = None
    backend: str | None = None
    attempts: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    source: Source = "cli"
    trusted: bool = True
    author: str | None = None
    created_at: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def _trusted_sources(self) -> Request:
        if self.source != "cli" and self.trusted:
            raise ValueError("only cli requests may be marked as trusted")
        return self
