from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from factory.errors import FactoryError

COMMIT_NAME = "factory-dungeon"
COMMIT_EMAIL = "factory-dungeon@localhost"


@dataclass(frozen=True)
class Worktree:
    repo: Path
    path: Path
    branch: str
    base_branch: str


class WorktreeManager:
    def __init__(self, repo: Path) -> None:
        self.repo = repo

    def _git(
        self,
        *args: str,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(cwd or self.repo), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def _must(self, *args: str, cwd: Path | None = None) -> str:
        completed = self._git(*args, cwd=cwd)
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise FactoryError(f"git {' '.join(args)} failed: {detail}")
        return completed.stdout.strip()

    def branch_exists(self, branch: str) -> bool:
        completed = self._git("show-ref", "--verify", f"refs/heads/{branch}")
        return completed.returncode == 0

    def current_branch(self, path: Path) -> str:
        return self._must("symbolic-ref", "--short", "HEAD", cwd=path)

    def ensure(self, path: Path, branch: str, base_branch: str) -> Worktree:
        if path.exists():
            if not (path / ".git").exists():
                raise FactoryError(f"worktree path exists but is not a git worktree: {path}")
            current = self.current_branch(path)
            if current != branch:
                raise FactoryError(f"worktree is on {current}, expected {branch}")
            return Worktree(self.repo, path, branch, base_branch)
        self._must("rev-parse", "--verify", f"{base_branch}^{{commit}}")
        path.parent.mkdir(parents=True, exist_ok=True)
        if self.branch_exists(branch):
            self._must("worktree", "add", str(path), branch)
        else:
            self._must("worktree", "add", "-b", branch, str(path), base_branch)
        return Worktree(self.repo, path, branch, base_branch)

    def commit_all(self, worktree: Path, message: str) -> str | None:
        self._must("add", "-A", cwd=worktree)
        status = self._must("status", "--porcelain", cwd=worktree)
        if not status:
            return None
        self._must(
            "-c",
            f"user.name={COMMIT_NAME}",
            "-c",
            f"user.email={COMMIT_EMAIL}",
            "commit",
            "-m",
            message,
            cwd=worktree,
        )
        return self._must("rev-parse", "HEAD", cwd=worktree)

    def changed_paths(self, worktree: Path, base_branch: str) -> list[str]:
        committed = self._must("diff", "--name-only", f"{base_branch}...HEAD", cwd=worktree)
        working = self._must("diff", "--name-only", "HEAD", cwd=worktree)
        untracked = self._must("ls-files", "--others", "--exclude-standard", cwd=worktree)
        paths = {line for line in committed.splitlines() if line}
        paths.update(line for line in working.splitlines() if line)
        paths.update(line for line in untracked.splitlines() if line)
        return sorted(paths)

    def has_changes(self, worktree: Path) -> bool:
        status = self._must("status", "--porcelain", cwd=worktree)
        return bool(status)

    def head(self, worktree: Path) -> str:
        return self._must("rev-parse", "HEAD", cwd=worktree)

    def resolve_base(self, base_branch: str) -> str:
        remote = f"origin/{base_branch}"
        if self._git("rev-parse", "--verify", f"{remote}^{{commit}}").returncode == 0:
            return remote
        return base_branch

    def diff(self, worktree: Path, base_ref: str) -> str:
        committed = self._git("diff", "--no-color", f"{base_ref}...HEAD", cwd=worktree)
        working = self._git("diff", "--no-color", "HEAD", cwd=worktree)
        parts = [part.strip() for part in (committed.stdout, working.stdout) if part.strip()]
        return "\n".join(parts)

    def diff_stat(self, worktree: Path, base_ref: str) -> str:
        committed = self._git("diff", "--stat", f"{base_ref}...HEAD", cwd=worktree)
        working = self._git("diff", "--stat", "HEAD", cwd=worktree)
        parts = [part.strip() for part in (committed.stdout, working.stdout) if part.strip()]
        return "\n".join(parts)
