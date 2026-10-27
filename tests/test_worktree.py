from __future__ import annotations

from pathlib import Path

import pytest

from dungeory.errors import DungeoryError
from dungeory.worktree import WorktreeManager


def test_ensure_creates_branch_and_worktree(git_repo: Path, tmp_path: Path) -> None:
    manager = WorktreeManager(git_repo)
    path = tmp_path / "wt"
    worktree = manager.ensure(path, "dungeory/s1", "main")
    assert worktree.path == path
    assert path.is_dir()
    assert manager.current_branch(path) == "dungeory/s1"
    assert manager.branch_exists("dungeory/s1")
    again = manager.ensure(path, "dungeory/s1", "main")
    assert again.path == path


def test_commit_and_changed_paths(git_repo: Path, tmp_path: Path) -> None:
    manager = WorktreeManager(git_repo)
    path = tmp_path / "wt"
    manager.ensure(path, "dungeory/s1", "main")
    (path / "new.txt").write_text("hello\n", encoding="utf-8")
    assert manager.has_changes(path)
    commit = manager.commit_all(path, "add file")
    assert commit is not None
    assert manager.head(path) == commit
    assert manager.changed_paths(path, "main") == ["new.txt"]
    assert not manager.has_changes(path)


def test_commit_without_changes_returns_none(git_repo: Path, tmp_path: Path) -> None:
    manager = WorktreeManager(git_repo)
    path = tmp_path / "wt"
    manager.ensure(path, "dungeory/s1", "main")
    assert manager.commit_all(path, "nothing") is None


def test_existing_non_worktree_path_fails(git_repo: Path, tmp_path: Path) -> None:
    path = tmp_path / "wt"
    path.mkdir()
    manager = WorktreeManager(git_repo)
    with pytest.raises(DungeoryError, match="not a git worktree"):
        manager.ensure(path, "dungeory/s1", "main")


def test_missing_base_branch_fails(git_repo: Path, tmp_path: Path) -> None:
    manager = WorktreeManager(git_repo)
    with pytest.raises(DungeoryError, match="rev-parse"):
        manager.ensure(tmp_path / "wt", "dungeory/s1", "missing")
