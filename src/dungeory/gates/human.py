from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path

from pydantic import BaseModel, Field

from dungeory.config import ProjectConfig

DEPENDENCY_FILES = frozenset(
    {
        "pyproject.toml",
        "requirements.txt",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "Cargo.toml",
        "Cargo.lock",
        "go.mod",
        "go.sum",
        "pom.xml",
        "build.gradle",
        "Gemfile",
        "Gemfile.lock",
    }
)

DIRECT_ALLOWLIST = (
    "docs/**",
    "*.md",
    "**/*.md",
    "LICENSE*",
    "CHANGELOG*",
    "COPYING*",
)

MAX_DIRECT_DIFF_LINES = 200


class HumanGate(BaseModel):
    human_required: bool
    reasons: list[str] = Field(default_factory=list)
    changed_paths: list[str] = Field(default_factory=list)
    diff_lines: int = 0


def assess_human_gate(
    project: ProjectConfig,
    changed_paths: list[str],
    diff_lines: int,
) -> HumanGate:
    if project.approval == "pr":
        return HumanGate(
            human_required=True,
            reasons=["approval policy is pr"],
            changed_paths=changed_paths,
            diff_lines=diff_lines,
        )
    reasons: list[str] = []
    dependencies = sorted(
        path for path in changed_paths if Path(path).name in DEPENDENCY_FILES
    )
    if dependencies:
        reasons.append(f"dependency files changed: {', '.join(dependencies[:5])}")
    if diff_lines > MAX_DIRECT_DIFF_LINES:
        reasons.append(f"diff is too large for direct merge ({diff_lines} lines)")
    outside = [
        path
        for path in changed_paths
        if not any(fnmatch(path, pattern) for pattern in DIRECT_ALLOWLIST)
    ]
    if outside:
        reasons.append(f"paths outside the allowlist: {', '.join(outside[:5])}")
    return HumanGate(
        human_required=bool(reasons),
        reasons=reasons,
        changed_paths=changed_paths,
        diff_lines=diff_lines,
    )
