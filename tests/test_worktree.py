from __future__ import annotations

from pathlib import Path

import pytest

from factory.errors import FactoryError
from factory.worktree import WorktreeManager


def test_ensure_creates_branch_and_worktree(git_repo: Path, tmp_path: Path) -> None:
    manager = WorktreeManager(git_repo)
    path = tmp_path / "wt"
    worktree = manager.ensure(path, "factory/s1", "main")
    assert worktree.path == path
    assert path.is_dir()
    assert manager.current_branch(path) == "factory/s1"
    assert manager.branch_exists("factory/s1")
    again = manager.ensure(path, "factory/s1", "main")
    assert again.path == path


def test_commit_and_changed_paths(git_repo: Path, tmp_path: Path) -> None:
    manager = WorktreeManager(git_repo)
    path = tmp_path / "wt"
    manager.ensure(path, "factory/s1", "main")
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
    manager.ensure(path, "factory/s1", "main")
    assert manager.commit_all(path, "nothing") is None


def test_existing_non_worktree_path_fails(git_repo: Path, tmp_path: Path) -> None:
    path = tmp_path / "wt"
    path.mkdir()
    manager = WorktreeManager(git_repo)
    with pytest.raises(FactoryError, match="not a git worktree"):
        manager.ensure(path, "factory/s1", "main")


def test_missing_base_branch_fails(git_repo: Path, tmp_path: Path) -> None:
    manager = WorktreeManager(git_repo)
    with pytest.raises(FactoryError, match="rev-parse"):
        manager.ensure(tmp_path / "wt", "factory/s1", "missing")
