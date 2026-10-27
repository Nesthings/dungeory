from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dungeory.cli import main
from dungeory.config import ProjectConfig
from dungeory.github import GhClient
from dungeory.store import SessionStore
from tests.support import ScriptedRunner, build_reviewing, make_fake_gh


@pytest.fixture
def remote_repo(git_repo: Path, tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "remote", "add", "origin", str(remote)], check=True
    )
    subprocess.run(["git", "-C", str(git_repo), "push", "-q", "-u", "origin", "main"], check=True)
    return remote


def test_cli_publish(
    home: Path,
    store: SessionStore,
    sandbox_project: ProjectConfig,
    remote_repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    fake_gh = make_fake_gh(tmp_path / "gh")
    monkeypatch.setattr(
        "dungeory.cli._make_gh_client",
        lambda project: GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=project.repo),
    )
    assert (
        main(
            [
                "--home",
                str(home),
                "publish",
                "--project",
                "sandbox",
                "--session",
                state.session_id,
            ]
        )
        == 0
    )
    published = store.load_state("sandbox", state.session_id)
    assert published.pr_url == "https://github.com/acme/demo/pull/7"
    assert published.pr_number == 7
