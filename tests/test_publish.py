from __future__ import annotations

import json
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from dungeory.config import GlobalConfig, ProjectConfig, resolve_settings
from dungeory.errors import DungeoryError
from dungeory.gates.deterministic import CIResult, CommandResult
from dungeory.github import GhClient
from dungeory.publish import Publisher, render_pr_title
from dungeory.state import Stage
from dungeory.store import SessionStore
from tests.support import (
    ScriptedRunner,
    build_reviewing,
    default_features,
    make_fake_gh,
)


@pytest.fixture
def remote_repo(git_repo: Path, tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    subprocess.run(["git", "-C", str(git_repo), "remote", "add", "origin", str(remote)], check=True)
    subprocess.run(["git", "-C", str(git_repo), "push", "-q", "-u", "origin", "main"], check=True)
    return remote


def commit_remote(git_repo: Path, path: str, content: str, message: str) -> None:
    target = git_repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(git_repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "-c", "user.name=T", "-c", "user.email=t@e",
         "commit", "-q", "-m", message],
        check=True,
    )
    subprocess.run(["git", "-C", str(git_repo), "push", "-q", "origin", "main"], check=True)


def make_publisher(
    store: SessionStore,
    project: ProjectConfig,
    fake_gh: Path,
) -> Publisher:
    return Publisher(
        store=store,
        project=project,
        settings=resolve_settings(GlobalConfig(), project),
        gh=GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=project.repo),
    )


def test_publish_rebases_pushes_and_creates_draft(
    store: SessionStore,
    sandbox_project: ProjectConfig,
    remote_repo: Path,
    git_repo: Path,
    tmp_path: Path,
) -> None:
    runner = ScriptedRunner()
    state = build_reviewing(store, sandbox_project, runner)
    commit_remote(git_repo, "REMOTE.md", "remote\n", "remote change")
    fake_gh = make_fake_gh(tmp_path / "gh")
    publisher = make_publisher(store, sandbox_project, fake_gh)

    published = publisher.publish(state)
    assert published.stage is Stage.REVIEWING
    assert published.pr_number == 7
    assert published.pr_url == "https://github.com/acme/demo/pull/7"
    assert published.pr_draft
    assert published.pr_head
    remote_head = subprocess.run(
        ["git", "--git-dir", str(remote_repo), "rev-parse", f"refs/heads/{published.branch}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert remote_head == published.pr_head
    session_dir = store.session_dir("sandbox", state.session_id)
    ci = json.loads((session_dir / "ci" / "0.json").read_text(encoding="utf-8"))
    assert ci["ok"] is True
    publish_ci = json.loads(
        (session_dir / "ci" / "publish-0.json").read_text(encoding="utf-8")
    )
    assert publish_ci["ok"] is True
    body = (session_dir / "pr-body.md").read_text(encoding="utf-8")
    assert "CI determinista" in body
    assert "Add subtract" in body
    assert "Agrega subtract" in body
    log = Path(str(fake_gh) + ".log").read_text(encoding="utf-8")
    assert "pr create --draft" in log
    worktree = session_dir / "worktree"
    subjects = subprocess.run(
        ["git", "-C", str(worktree), "log", "--format=%s", "-3"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "remote change" in subjects

    again = publisher.publish(published)
    assert again.pr_number == 7
    log_again = Path(str(fake_gh) + ".log").read_text(encoding="utf-8")
    assert log_again.count("pr create") == 1
    assert "api --method PATCH repos/acme/demo/pulls/7" in log_again


def test_publish_rebase_conflict_blocks(
    store: SessionStore,
    sandbox_project: ProjectConfig,
    remote_repo: Path,
    git_repo: Path,
    tmp_path: Path,
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    commit_remote(
        git_repo,
        "sandbox_math/core.py",
        "def add(left: int, right: int) -> int:\n    return left + right\n\n# remote\n",
        "remote core change",
    )
    fake_gh = make_fake_gh(tmp_path / "gh")
    publisher = make_publisher(store, sandbox_project, fake_gh)
    with pytest.raises(DungeoryError, match="rebase conflict"):
        publisher.publish(state)
    blocked = store.load_state("sandbox", state.session_id)
    assert blocked.stage is Stage.BLOCKED_HUMAN
    assert "rebase conflict" in (blocked.blocked_reason or "")
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "publish.conflict" in events
    assert not Path(str(fake_gh) + ".log").exists()


def test_publish_ci_failure_reworks(
    store: SessionStore,
    sandbox_project: ProjectConfig,
    remote_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())

    def failing_ci(*args: object, **kwargs: object) -> CIResult:
        return CIResult(
            ok=False,
            duration_s=0.01,
            results=[
                CommandResult(
                    name="test",
                    command="false",
                    exit_code=1,
                    duration_s=0.01,
                )
            ],
        )

    monkeypatch.setattr("dungeory.publish.run_ci", failing_ci)
    fake_gh = make_fake_gh(tmp_path / "gh")
    publisher = make_publisher(store, sandbox_project, fake_gh)
    with pytest.raises(DungeoryError, match="CI failed after rebase"):
        publisher.publish(state)
    reworking = store.load_state("sandbox", state.session_id)
    assert reworking.stage is Stage.REWORKING
    ci = json.loads(
        (store.session_dir("sandbox", state.session_id) / "ci" / "publish-0.json").read_text(
            encoding="utf-8"
        )
    )
    assert ci["ok"] is False
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "publish.ci_failed" in events
    assert not Path(str(fake_gh) + ".log").exists()


def test_publish_is_serialized_per_project(
    store: SessionStore,
    sandbox_project: ProjectConfig,
    remote_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = ScriptedRunner()
    first = build_reviewing(store, sandbox_project, runner)
    second = build_reviewing(store, sandbox_project, runner)
    fake_gh = make_fake_gh(tmp_path / "gh")
    active = 0
    max_active = 0
    guard = threading.Lock()

    def slow_ci(*args: object, **kwargs: object) -> CIResult:
        nonlocal active, max_active
        with guard:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.2)
        with guard:
            active -= 1
        return CIResult(
            ok=True,
            duration_s=0.2,
            results=[
                CommandResult(
                    name="test",
                    command="true",
                    exit_code=0,
                    duration_s=0.2,
                )
            ],
        )

    monkeypatch.setattr("dungeory.publish.run_ci", slow_ci)
    publisher = make_publisher(store, sandbox_project, fake_gh)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(publisher.publish, [first, second]))
    assert all(result.pr_url for result in results)
    assert max_active == 1


def test_pr_title_for_multiple_features() -> None:
    features = default_features()
    assert render_pr_title(features) == "[dungeory] F-001: Add subtract"
    features.features.append(
        features.features[0].model_copy(update={"id": "F-002", "title": "Second"})
    )
    assert render_pr_title(features) == "[dungeory] F-001: Add subtract (+1)"


def test_publish_after_approval_marks_pr_ready(
    store: SessionStore,
    sandbox_project: ProjectConfig,
    remote_repo: Path,
    tmp_path: Path,
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    state.transition(Stage.APPROVED)
    store.save_state(state)
    fake_gh = make_fake_gh(tmp_path / "gh")
    publisher = make_publisher(store, sandbox_project, fake_gh)
    published = publisher.publish(state)
    assert published.stage is Stage.PR_OPENED
    assert published.pr_draft is False
    log = Path(str(fake_gh) + ".log").read_text(encoding="utf-8")
    assert "pr ready 7" in log
    events = [event.type for event in store.read_events("sandbox", state.session_id)]
    assert "pr.ready" in events
