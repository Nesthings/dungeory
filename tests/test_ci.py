from __future__ import annotations

import sys
from pathlib import Path

import pytest

from dungeory.config import Commands
from dungeory.gates.deterministic import run_ci


def py(code: str) -> str:
    return f'{sys.executable} -c "{code}"'


def test_ci_passes(git_repo: Path) -> None:
    (git_repo / "ok.txt").write_text("ok\n", encoding="utf-8")
    commands = Commands(test=py("import pathlib; pathlib.Path('ok.txt').exists() or exit(1)"))
    result = run_ci(git_repo, commands)
    assert result.ok
    assert result.failed_commands == []
    assert len(result.results) == 1


def test_ci_fails_and_stops(git_repo: Path) -> None:
    commands = Commands(
        test=py("raise SystemExit(3)"),
        lint=py("open('should-not-run.txt', 'w').write('x')"),
    )
    result = run_ci(git_repo, commands)
    assert not result.ok
    assert result.failed_commands == ["test"]
    assert len(result.results) == 1
    assert not (git_repo / "should-not-run.txt").exists()


def test_ci_timeout(git_repo: Path) -> None:
    commands = Commands(test=py("import time; time.sleep(3)"))
    result = run_ci(git_repo, commands, timeout_s=1)
    assert not result.ok
    assert result.results[0].timed_out
    assert result.results[0].exit_code == -1


def test_ci_sanitizes_secrets(git_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "super-secret")
    commands = Commands(
        test=py("import os; print(os.environ.get('OPENCODE_GO_API_KEY', 'missing'))")
    )
    result = run_ci(git_repo, commands)
    assert result.ok
    assert "super-secret" not in result.results[0].stdout
    assert "missing" in result.results[0].stdout


def test_empty_commands_pass(git_repo: Path) -> None:
    result = run_ci(git_repo, Commands())
    assert result.ok
    assert result.results == []
