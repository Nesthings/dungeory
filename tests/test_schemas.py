from __future__ import annotations

import pytest
from pydantic import ValidationError

from dungeory.schemas import (
    Feature,
    FeatureList,
    Finding,
    Request,
    Review,
    Verdict,
)


def make_feature(feature_id: str, *, depends_on: list[str] | None = None) -> Feature:
    return Feature(
        id=feature_id,
        title="Feature",
        description="Something useful.",
        acceptance_tests=["it works"],
        depends_on=depends_on or [],
    )


def test_feature_list_rejects_duplicate_ids() -> None:
    with pytest.raises(ValidationError, match="unique"):
        FeatureList(features=[make_feature("F-001"), make_feature("F-001")])


def test_feature_list_rejects_unknown_dependency() -> None:
    with pytest.raises(ValidationError, match="unknown feature"):
        FeatureList(features=[make_feature("F-001", depends_on=["F-999"])])


def test_feature_list_accepts_known_dependency() -> None:
    feature_list = FeatureList(
        features=[make_feature("F-001"), make_feature("F-002", depends_on=["F-001"])]
    )
    assert feature_list.ids() == ["F-001", "F-002"]


def test_failing_review_requires_blocking_finding() -> None:
    with pytest.raises(ValidationError, match="failing review"):
        Review(role="code", verdict="fail", findings=[])


def test_low_severity_is_not_blocking() -> None:
    review = Review(
        role="code",
        verdict="pass",
        findings=[Finding(severity="low", file="a.py", message="nit")],
    )
    assert review.blocking_findings == []


def test_verdict_approves_clean_reviews() -> None:
    reviews = [
        Review(role="code", verdict="pass"),
        Review(role="security", verdict="pass"),
    ]
    verdict = Verdict.from_reviews(reviews, iteration=0, max_iterations=3)
    assert verdict.approved
    assert verdict.next_action == "approve"


def test_verdict_rework_then_escalate() -> None:
    review = Review(
        role="code",
        verdict="fail",
        findings=[
            Finding(severity="high", file="a.py", line=3, message="boom"),
        ],
    )
    rework = Verdict.from_reviews([review], iteration=0, max_iterations=2)
    assert not rework.approved
    assert rework.next_action == "rework"
    escalate = Verdict.from_reviews([review], iteration=2, max_iterations=2)
    assert escalate.next_action == "escalate"
    assert len(escalate.blocking_findings) == 1


def test_request_trust_rules() -> None:
    assert Request(text="hi").trusted
    assert not Request(text="hi", source="github", trusted=False).trusted
    with pytest.raises(ValidationError, match="only cli"):
        Request(text="hi", source="github", trusted=True)


def test_request_requires_text() -> None:
    with pytest.raises(ValidationError):
        Request(text="")
