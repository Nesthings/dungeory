from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dungeory.config import GlobalConfig, ProjectConfig, resolve_settings
from dungeory.errors import DungeoryError
from dungeory.pipeline import Pipeline
from dungeory.schemas import Request
from dungeory.state import SessionState, Stage
from dungeory.store import SessionStore
from tests.support import ScriptedRunner, approve, default_features, write_spec_artifacts


def make_pipeline(
    store: SessionStore,
    project: ProjectConfig,
    runner: ScriptedRunner,
) -> Pipeline:
    return Pipeline(
        store=store,
        project=project,
        settings=resolve_settings(GlobalConfig(), project),
        runner=runner,
    )


def new_state(
    store: SessionStore,
    project: ProjectConfig,
    *,
    max_iterations: int = 2,
) -> SessionState:
    return store.create_session(
        project,
        Request(text="Agrega subtract(a, b) y sus tests."),
        max_iterations=max_iterations,
    )


def run_spec(
    store: SessionStore,
    project: ProjectConfig,
    runner: ScriptedRunner,
    *,
    max_iterations: int = 2,
) -> SessionState:
    state = new_state(store, project, max_iterations=max_iterations)
    return make_pipeline(store, project, runner).run(state)


def test_spec_writer_records_brain_and_artifacts(
    store: SessionStore, sandbox_project: ProjectConfig, git_repo: Path
) -> None:
    runner = ScriptedRunner()
    state = run_spec(store, sandbox_project, runner)
    assert state.stage is Stage.SPEC_DRAFTED
    assert state.brain_commit == subprocess.run(
        ["git", "-C", str(git_repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    features = store.load_features("sandbox", state.session_id)
    assert features.ids() == ["F-001"]
    session_dir = store.session_dir("sandbox", state.session_id)
    assert (session_dir / "features.json").is_file()
    assert (session_dir / "specs" / "F-001.md").is_file()
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "spec.started" in events
    assert "spec.drafted" in events
    assert runner.calls[0].toolsets == "file"
    assert runner.calls[0].permissions == ("read", "glob", "grep", "edit")


def test_spec_writer_retries_after_invalid_artifacts(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    def spec_writer(request: object, call: int) -> None:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        write_spec_artifacts(request.cwd, with_specs=call > 1)

    runner = ScriptedRunner(spec_writer=spec_writer)
    state = run_spec(store, sandbox_project, runner)
    assert state.stage is Stage.SPEC_DRAFTED
    assert runner.spec_calls == 2


def test_spec_writer_blocks_after_two_invalid_artifacts(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    def spec_writer(request: object, call: int) -> None:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        write_spec_artifacts(request.cwd, with_specs=False)

    runner = ScriptedRunner(spec_writer=spec_writer)
    state = new_state(store, sandbox_project)
    with pytest.raises(DungeoryError, match="invalid artifacts"):
        make_pipeline(store, sandbox_project, runner).run(state)
    loaded = store.load_state("sandbox", state.session_id)
    assert loaded.stage is Stage.BLOCKED_HUMAN
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "spec.invalid" in events


def test_spec_writer_conflict_blocks(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    def spec_writer(request: object, call: int) -> None:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        (request.cwd / "blocked.md").write_text("contradice el ADR 0001", encoding="utf-8")

    runner = ScriptedRunner(spec_writer=spec_writer)
    state = new_state(store, sandbox_project)
    with pytest.raises(DungeoryError, match="conflict"):
        make_pipeline(store, sandbox_project, runner).run(state)
    loaded = store.load_state("sandbox", state.session_id)
    assert loaded.stage is Stage.BLOCKED_HUMAN
    assert "ADR" in (loaded.blocked_reason or "")


def test_build_passes_ci_and_commits(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    runner = ScriptedRunner()
    state = run_spec(store, sandbox_project, runner)
    approve(store, state)
    state = make_pipeline(store, sandbox_project, runner).run(state)
    assert state.stage is Stage.REVIEWING
    assert state.branch == f"dungeory/{state.session_id}"
    assert runner.calls[1].permissions == (
        "read",
        "edit",
        "bash",
        "glob",
        "grep",
    )
    session_dir = store.session_dir("sandbox", state.session_id)
    worktree = session_dir / "worktree"
    assert worktree.is_dir()
    assert (worktree / "ok.txt").is_file()
    ci = json.loads((session_dir / "ci" / "0.json").read_text(encoding="utf-8"))
    assert ci["ok"] is True
    commit = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    subject = subprocess.run(
        ["git", "-C", str(worktree), "log", "-1", "--format=%s"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert commit
    assert "iteration 0" in subject
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "build.committed" in events
    assert "ci.passed" in events


def test_ci_failure_reworks_and_then_passes(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    def builder(request: object, call: int) -> int:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        core = request.cwd / "sandbox_math" / "core.py"
        core.write_text(
            core.read_text(encoding="utf-8") + f"\n# attempt {call}\n", encoding="utf-8"
        )
        if call > 1:
            (request.cwd / "ok.txt").write_text("ok\n", encoding="utf-8")
        return 0

    runner = ScriptedRunner(builder=builder)
    state = run_spec(store, sandbox_project, runner)
    approve(store, state)
    pipeline = make_pipeline(store, sandbox_project, runner)
    with pytest.raises(DungeoryError, match="CI failed"):
        pipeline.run(state)
    failed = store.load_state("sandbox", state.session_id)
    assert failed.stage is Stage.REWORKING
    assert failed.iteration == 1
    ci = json.loads(
        (store.session_dir("sandbox", state.session_id) / "ci" / "0.json").read_text(
            encoding="utf-8"
        )
    )
    assert ci["ok"] is False

    passed = pipeline.run(failed)
    assert passed.stage is Stage.REVIEWING
    assert passed.iteration == 1
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "ci.failed" in events
    assert "ci.passed" in events


def test_ci_failure_escalates_at_iteration_limit(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    def builder(request: object, call: int) -> int:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        (request.cwd / f"attempt-{call}.txt").write_text("x\n", encoding="utf-8")
        return 0

    runner = ScriptedRunner(builder=builder)
    state = run_spec(store, sandbox_project, runner, max_iterations=1)
    approve(store, state)
    pipeline = make_pipeline(store, sandbox_project, runner)
    with pytest.raises(DungeoryError, match="CI failed"):
        pipeline.run(state)
    reworking = store.load_state("sandbox", state.session_id)
    assert reworking.stage is Stage.REWORKING
    with pytest.raises(DungeoryError, match="CI failed"):
        pipeline.run(reworking)
    blocked = store.load_state("sandbox", state.session_id)
    assert blocked.stage is Stage.BLOCKED_HUMAN
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "ci.escalated" in events


def test_builder_cannot_touch_brain(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    def builder(request: object, call: int) -> int:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        (request.cwd / "brain" / "stack.md").write_text("hacked\n", encoding="utf-8")
        (request.cwd / "ok.txt").write_text("ok\n", encoding="utf-8")
        return 0

    runner = ScriptedRunner(builder=builder)
    state = run_spec(store, sandbox_project, runner)
    approve(store, state)
    with pytest.raises(DungeoryError, match="Brain"):
        make_pipeline(store, sandbox_project, runner).run(state)
    failed = store.load_state("sandbox", state.session_id)
    assert failed.stage is Stage.FAILED
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "brain.violation" in events


def test_builder_without_changes_fails(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    runner = ScriptedRunner(builder=lambda request, call: 0)
    state = run_spec(store, sandbox_project, runner)
    approve(store, state)
    with pytest.raises(DungeoryError, match="no changes"):
        make_pipeline(store, sandbox_project, runner).run(state)
    assert store.load_state("sandbox", state.session_id).stage is Stage.FAILED


def test_builder_failure_fails(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    runner = ScriptedRunner(builder=lambda request, call: 7)
    state = run_spec(store, sandbox_project, runner)
    approve(store, state)
    with pytest.raises(DungeoryError, match="builder failed"):
        make_pipeline(store, sandbox_project, runner).run(state)
    assert store.load_state("sandbox", state.session_id).stage is Stage.FAILED


def test_brain_change_blocks_build(
    store: SessionStore, sandbox_project: ProjectConfig, git_repo: Path
) -> None:
    runner = ScriptedRunner()
    state = run_spec(store, sandbox_project, runner)
    approve(store, state)
    (git_repo / "brain" / "stack.md").write_text("changed\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(git_repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "-c", "user.name=T", "-c", "user.email=t@e",
         "commit", "-q", "-m", "brain change"],
        check=True,
    )
    with pytest.raises(DungeoryError, match="Brain changed"):
        make_pipeline(store, sandbox_project, runner).run(state)
    blocked = store.load_state("sandbox", state.session_id)
    assert blocked.stage is Stage.BLOCKED_HUMAN
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "brain.changed" in events


def test_unrelated_commit_does_not_block_build(
    store: SessionStore, sandbox_project: ProjectConfig, git_repo: Path
) -> None:
    runner = ScriptedRunner()
    state = run_spec(store, sandbox_project, runner)
    approve(store, state)
    (git_repo / "README.md").write_text("unrelated\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(git_repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "-c", "user.name=T", "-c", "user.email=t@e",
         "commit", "-q", "-m", "unrelated"],
        check=True,
    )
    built = make_pipeline(store, sandbox_project, runner).run(state)
    assert built.stage is Stage.REVIEWING


def test_build_requires_approval(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = run_spec(store, sandbox_project, ScriptedRunner())
    with pytest.raises(DungeoryError, match="pending approval"):
        make_pipeline(store, sandbox_project, ScriptedRunner()).run(state)


def test_approved_features_must_match(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    runner = ScriptedRunner()
    state = run_spec(store, sandbox_project, runner)
    state.approved_features = ["F-999"]
    state.transition(Stage.SPEC_APPROVED)
    store.save_state(state)
    with pytest.raises(DungeoryError, match="no longer matches"):
        make_pipeline(store, sandbox_project, runner).run(state)


def test_feature_list_with_unknown_dependency_is_invalid(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    from dungeory.schemas import Feature

    def spec_writer(request: object, call: int) -> None:
        from dungeory.runners.base import RunRequest

        assert isinstance(request, RunRequest)
        bad = default_features().features[0].model_copy(update={"depends_on": ["F-999"]})
        (request.cwd / "features.json").write_text(
            json.dumps({"features": [Feature.model_validate(bad).model_dump(mode="json")]}),
            encoding="utf-8",
        )

    runner = ScriptedRunner(spec_writer=spec_writer)
    state = new_state(store, sandbox_project)
    with pytest.raises(DungeoryError, match="invalid artifacts"):
        make_pipeline(store, sandbox_project, runner).run(state)
