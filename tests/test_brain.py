from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dungeory.brain import load_brain
from dungeory.errors import DungeoryError


def test_load_brain_reads_stack_and_adrs(git_repo: Path) -> None:
    context = load_brain(git_repo)
    assert context.files == ("brain/stack.md", "brain/adr/0001-stdlib.md")
    assert "solo stdlib" in context.text
    assert "ADR 0001" in context.text
    assert context.commit == subprocess.run(
        ["git", "-C", str(git_repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def test_missing_brain_is_empty(git_repo: Path) -> None:
    subprocess.run(["git", "-C", str(git_repo), "rm", "-q", "-r", "brain"], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "-c", "user.name=T", "-c", "user.email=t@e",
         "commit", "-q", "-m", "remove brain"],
        check=True,
    )
    context = load_brain(git_repo)
    assert context.empty
    assert context.text == ""


def test_brain_truncates(git_repo: Path) -> None:
    big = "x" * 5000
    (git_repo / "brain" / "adr" / "0002-big.md").write_text(big, encoding="utf-8")
    subprocess.run(["git", "-C", str(git_repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "-c", "user.name=T", "-c", "user.email=t@e",
         "commit", "-q", "-m", "big"],
        check=True,
    )
    context = load_brain(git_repo, max_chars=1000)
    assert "truncated" in context.text
    assert len(context.text) < 3000


def test_non_git_repo_fails(tmp_path: Path) -> None:
    with pytest.raises(DungeoryError, match="no HEAD"):
        load_brain(tmp_path)
