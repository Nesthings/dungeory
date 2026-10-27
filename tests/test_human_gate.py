from __future__ import annotations

from pathlib import Path

from dungeory.config import ProjectConfig
from dungeory.gates.human import assess_human_gate


def project(tmp_path: Path, approval: str = "direct") -> ProjectConfig:
    return ProjectConfig(slug="demo", repo=tmp_path, approval=approval)


def test_pr_policy_always_requires_human(tmp_path: Path) -> None:
    gate = assess_human_gate(project(tmp_path, "pr"), ["docs/readme.md"], 1)
    assert gate.human_required
    assert "approval policy" in gate.reasons[0]


def test_direct_docs_only_is_allowed(tmp_path: Path) -> None:
    gate = assess_human_gate(
        project(tmp_path),
        ["docs/guide.md", "README.md", "CHANGELOG.md"],
        20,
    )
    assert not gate.human_required
    assert gate.reasons == []


def test_direct_code_requires_human(tmp_path: Path) -> None:
    gate = assess_human_gate(project(tmp_path), ["src/app.py"], 10)
    assert gate.human_required
    assert any("allowlist" in reason for reason in gate.reasons)


def test_direct_dependency_requires_human(tmp_path: Path) -> None:
    gate = assess_human_gate(project(tmp_path), ["pyproject.toml"], 2)
    assert gate.human_required
    assert any("dependency" in reason for reason in gate.reasons)


def test_direct_large_diff_requires_human(tmp_path: Path) -> None:
    gate = assess_human_gate(project(tmp_path), ["docs/guide.md"], 300)
    assert gate.human_required
    assert any("too large" in reason for reason in gate.reasons)
