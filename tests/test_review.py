from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dungeory.cli import main
from dungeory.config import GlobalConfig, ProjectConfig, resolve_settings
from dungeory.errors import DungeoryError
from dungeory.github import GhClient
from dungeory.review import (
    PRSync,
    Reviewer,
    extract_json_object,
    parse_review,
    result_text,
)
from dungeory.schemas import RunResult
from dungeory.state import SessionState, Stage
from dungeory.store import SessionStore
from tests.support import (
    ReviewRunner,
    ScriptedRunner,
    build_reviewing,
    make_fake_gh,
)

PASS = json.dumps(
    {"role": "code", "verdict": "pass", "findings": [], "summary": "looks good"}
)
FAIL = json.dumps(
    {
        "role": "code",
        "verdict": "fail",
        "findings": [
            {
                "severity": "high",
                "file": "sandbox_math/core.py",
                "line": 1,
                "message": "subtraction returns the wrong value",
            }
        ],
        "summary": "blocking bug",
    }
)


def make_reviewer(
    store: SessionStore,
    project: ProjectConfig,
    runner: ReviewRunner,
    *,
    gh: GhClient | None = None,
) -> Reviewer:
    return Reviewer(
        store=store,
        project=project,
        settings=resolve_settings(GlobalConfig(), project),
        runner=runner,
        gh=gh,
    )


def test_review_pass_creates_artifacts(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    reviewer = make_reviewer(store, sandbox_project, ReviewRunner([PASS]))
    reviewed = reviewer.review(state)
    assert reviewed.stage is Stage.APPROVED
    assert reviewed.review_verdict == "pass"
    assert reviewed.human_required is True
    session_dir = store.session_dir("sandbox", state.session_id)
    assert (session_dir / "reviews" / "code-0.json").is_file()
    assert (session_dir / "reviews" / "code-0.raw.txt").is_file()
    verdict = json.loads((session_dir / "verdicts" / "0.json").read_text(encoding="utf-8"))
    assert verdict["review"]["verdict"] == "pass"
    assert verdict["human_gate"]["human_required"] is True
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "review.passed" in events


def test_review_fail_reworks(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    reviewer = make_reviewer(store, sandbox_project, ReviewRunner([FAIL]))
    with pytest.raises(DungeoryError, match="blocking findings"):
        reviewer.review(state)
    failed = store.load_state("sandbox", state.session_id)
    assert failed.stage is Stage.REWORKING
    assert failed.iteration == 1
    assert failed.review_verdict == "fail"
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "review.failed" in events


def test_review_fail_escalates_at_limit(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    state.iteration = state.max_iterations
    store.save_state(state)
    reviewer = make_reviewer(store, sandbox_project, ReviewRunner([FAIL]))
    with pytest.raises(DungeoryError, match="human review required"):
        reviewer.review(state)
    blocked = store.load_state("sandbox", state.session_id)
    assert blocked.stage is Stage.BLOCKED_HUMAN
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "review.escalated" in events


def test_review_retries_invalid_json(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    runner = ReviewRunner(["not json", PASS])
    reviewer = make_reviewer(store, sandbox_project, runner)
    reviewed = reviewer.review(state)
    assert reviewed.stage is Stage.APPROVED
    assert len(runner.calls) == 2


def test_review_blocks_after_invalid_json(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    runner = ReviewRunner(["not json", "still not json"])
    reviewer = make_reviewer(store, sandbox_project, runner)
    with pytest.raises(DungeoryError, match="valid review"):
        reviewer.review(state)
    blocked = store.load_state("sandbox", state.session_id)
    assert blocked.stage is Stage.BLOCKED_HUMAN
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "review.invalid" in events


def test_reviewer_failure_blocks(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    reviewer = make_reviewer(
        store,
        sandbox_project,
        ReviewRunner([PASS], exit_code=1),
    )
    with pytest.raises(DungeoryError, match="reviewer exited"):
        reviewer.review(state)
    assert store.load_state("sandbox", state.session_id).stage is Stage.BLOCKED_HUMAN


def test_review_blocks_huge_diff(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    worktree = store.session_dir("sandbox", state.session_id) / "worktree"
    (worktree / "sandbox_math" / "core.py").write_text(
        "# " + ("x" * 130_000) + "\n", encoding="utf-8"
    )
    runner = ReviewRunner([PASS])
    reviewer = make_reviewer(store, sandbox_project, runner)
    with pytest.raises(DungeoryError, match="too large"):
        reviewer.review(state)
    blocked = store.load_state("sandbox", state.session_id)
    assert blocked.stage is Stage.BLOCKED_HUMAN
    assert runner.calls == []
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "review.diff_too_large" in events


def test_review_blocks_brain_change(
    store: SessionStore, sandbox_project: ProjectConfig, git_repo: Path
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    (git_repo / "brain" / "stack.md").write_text("changed\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(git_repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "-c", "user.name=T", "-c", "user.email=t@e",
         "commit", "-q", "-m", "brain"],
        check=True,
    )
    reviewer = make_reviewer(store, sandbox_project, ReviewRunner([PASS]))
    with pytest.raises(DungeoryError, match="Brain changed"):
        reviewer.review(state)
    assert store.load_state("sandbox", state.session_id).stage is Stage.BLOCKED_HUMAN


def test_review_pass_marks_pr_ready(
    store: SessionStore, sandbox_project: ProjectConfig, tmp_path: Path
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    state.pr_number = 7
    state.pr_url = "https://github.com/acme/demo/pull/7"
    state.pr_draft = True
    store.save_state(state)
    fake_gh = make_fake_gh(tmp_path / "gh")
    gh = GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=sandbox_project.repo)
    reviewer = make_reviewer(store, sandbox_project, ReviewRunner([PASS]), gh=gh)
    reviewed = reviewer.review(state)
    assert reviewed.stage is Stage.PR_OPENED
    assert reviewed.pr_draft is False
    log = Path(str(fake_gh) + ".log").read_text(encoding="utf-8")
    assert "pr comment 7" in log
    assert "pr ready 7" in log
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "pr.ready" in events


def _pr_opened(
    store: SessionStore, project: ProjectConfig
) -> SessionState:
    state = build_reviewing(store, project, ScriptedRunner())
    state.pr_number = 7
    state.pr_url = "https://github.com/acme/demo/pull/7"
    state.transition(Stage.APPROVED)
    state.transition(Stage.PR_OPENED)
    store.save_state(state)
    return state


def test_sync_pr_merged_marks_done(
    store: SessionStore, sandbox_project: ProjectConfig, tmp_path: Path
) -> None:
    state = _pr_opened(store, sandbox_project)
    fake_gh = make_fake_gh(tmp_path / "gh")
    Path(str(fake_gh) + ".merged").touch()
    sync = PRSync(
        store=store,
        gh=GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=sandbox_project.repo),
    )
    done = sync.sync(state)
    assert done.stage is Stage.DONE
    assert done.pr_state == "MERGED"
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "pr.merged" in events


def test_sync_pr_closed_blocks(
    store: SessionStore, sandbox_project: ProjectConfig, tmp_path: Path
) -> None:
    state = _pr_opened(store, sandbox_project)
    fake_gh = make_fake_gh(tmp_path / "gh")
    Path(str(fake_gh) + ".closed").touch()
    sync = PRSync(
        store=store,
        gh=GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=sandbox_project.repo),
    )
    blocked = sync.sync(state)
    assert blocked.stage is Stage.BLOCKED_HUMAN
    assert "closed" in (blocked.blocked_reason or "")


def test_sync_pr_open_keeps_state(
    store: SessionStore, sandbox_project: ProjectConfig, tmp_path: Path
) -> None:
    state = _pr_opened(store, sandbox_project)
    fake_gh = make_fake_gh(tmp_path / "gh")
    sync = PRSync(
        store=store,
        gh=GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=sandbox_project.repo),
    )
    same = sync.sync(state)
    assert same.stage is Stage.PR_OPENED
    assert same.pr_state == "OPEN"


def test_parse_review_accepts_fences_and_defaults_role() -> None:
    text = "```json\n" + json.dumps({"verdict": "pass", "findings": []}) + "\n```"
    review = parse_review(text)
    assert review.role == "code"
    assert review.verdict == "pass"


def test_parse_review_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="JSON"):
        extract_json_object("no json here")
    with pytest.raises(ValueError, match="failing review"):
        parse_review(json.dumps({"verdict": "fail", "findings": []}))


def test_result_text() -> None:
    result = RunResult(
        role="reviewer",
        exit_code=0,
        duration_s=0.1,
        events=[{"type": "result", "text": "hello"}],
    )
    assert result_text(result) == "hello"
    empty = RunResult(role="reviewer", exit_code=0, duration_s=0.1)
    assert result_text(empty) == ""


def test_cli_review(
    home: Path,
    store: SessionStore,
    sandbox_project: ProjectConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    fake_gh = make_fake_gh(tmp_path / "gh")
    runner = ReviewRunner([PASS])
    monkeypatch.setattr("dungeory.cli._make_runner", lambda store, state, settings: runner)
    monkeypatch.setattr(
        "dungeory.cli._make_gh_client",
        lambda project: GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=project.repo),
    )
    assert (
        main(
            [
                "--home",
                str(home),
                "review",
                "--project",
                "sandbox",
                "--session",
                state.session_id,
            ]
        )
        == 0
    )
    assert store.load_state("sandbox", state.session_id).stage is Stage.APPROVED
