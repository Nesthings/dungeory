from __future__ import annotations

from pathlib import Path

import pytest

from dungeory.cli import main
from dungeory.config import ProjectConfig
from dungeory.schemas import Request
from dungeory.state import Stage
from dungeory.store import SessionStore
from tests.support import ScriptedRunner, approve


def run(home: Path, *args: str) -> int:
    return main(["--home", str(home), *args])


def test_cli_run_spec_and_build(
    home: Path,
    store: SessionStore,
    sandbox_project: ProjectConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = ScriptedRunner()
    monkeypatch.setattr("dungeory.cli._make_runner", lambda store, state, settings: runner)
    state = store.create_session(
        sandbox_project,
        Request(text="Agrega subtract y sus tests."),
        max_iterations=2,
    )
    assert (
        run(
            home,
            "run",
            "--project",
            "sandbox",
            "--session",
            state.session_id,
        )
        == 0
    )
    loaded = store.load_state("sandbox", state.session_id)
    assert loaded.stage is Stage.SPEC_DRAFTED

    approve(store, loaded)
    assert (
        run(
            home,
            "run",
            "--project",
            "sandbox",
            "--session",
            state.session_id,
        )
        == 0
    )
    built = store.load_state("sandbox", state.session_id)
    assert built.stage is Stage.REVIEWING
    assert built.branch == f"dungeory/{state.session_id}"


def test_cli_run_returns_error_when_ci_fails(
    home: Path,
    store: SessionStore,
    sandbox_project: ProjectConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def builder(request: object, call: int) -> int:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        (request.cwd / "partial.txt").write_text("partial\n", encoding="utf-8")
        return 0

    runner = ScriptedRunner(builder=builder)
    monkeypatch.setattr("dungeory.cli._make_runner", lambda store, state, settings: runner)
    state = store.create_session(
        sandbox_project,
        Request(text="Agrega subtract."),
        max_iterations=2,
    )
    assert run(home, "run", "--project", "sandbox", "--session", state.session_id) == 0
    loaded = store.load_state("sandbox", state.session_id)
    approve(store, loaded)
    assert run(home, "run", "--project", "sandbox", "--session", state.session_id) == 2
    failed = store.load_state("sandbox", state.session_id)
    assert failed.stage is Stage.REWORKING
