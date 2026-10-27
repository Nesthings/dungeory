from __future__ import annotations

import json
from pathlib import Path

import pytest

from dungeory.cli import main
from dungeory.schemas import FeatureList
from dungeory.state import Stage
from dungeory.store import SessionStore


def run(home: Path, *args: str) -> int:
    return main(["--home", str(home), *args])


def test_init_and_project_init(home: Path, repo: Path) -> None:
    assert run(home, "init") == 0
    assert (home / "global" / "global.toml").is_file()
    assert run(home, "init") == 2
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    assert (home / "projects" / "demo" / "project.toml").is_file()


def test_new_status_logs_and_list(
    home: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    capsys.readouterr()
    assert run(home, "new", "--project", "demo", "--request", "Do it") == 0
    payload = json.loads(capsys.readouterr().out)
    session_id = payload["session_id"]
    assert payload["stage"] == "received"

    assert run(home, "status", "--project", "demo", "--session", str(session_id)) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["state"]["session_id"] == session_id
    assert status["events"][0]["type"] == "session.created"

    assert run(home, "logs", "--project", "demo", "--session", str(session_id)) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert json.loads(lines[0])["type"] == "session.created"

    assert run(home, "list", "--project", "demo") == 0
    assert str(session_id) in capsys.readouterr().out

    assert run(home, "list", "--project", "demo", "--json") == 0
    listing = json.loads(capsys.readouterr().out)
    assert listing[0]["session_id"] == session_id


def test_approve_features(
    home: Path,
    repo: Path,
    features: FeatureList,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    capsys.readouterr()
    assert run(home, "new", "--project", "demo", "--request", "Do it") == 0
    session_id = json.loads(capsys.readouterr().out)["session_id"]

    store = SessionStore(home)
    state = store.load_state("demo", str(session_id))
    state.transition(Stage.SPEC_DRAFTED)
    store.save_state(state)
    store.write_features(state, features)

    assert run(home, "approve", "--project", "demo", "--session", str(session_id)) == 0
    approved = json.loads(capsys.readouterr().out)
    assert approved["stage"] == "spec_approved"
    assert approved["approved_features"] == ["F-001", "F-002"]

    assert run(home, "approve", "--project", "demo", "--session", str(session_id)) == 2


def test_approve_requires_features(
    home: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    capsys.readouterr()
    assert run(home, "new", "--project", "demo", "--request", "Do it") == 0
    session_id = json.loads(capsys.readouterr().out)["session_id"]
    store = SessionStore(home)
    state = store.load_state("demo", str(session_id))
    state.transition(Stage.SPEC_DRAFTED)
    store.save_state(state)
    assert run(home, "approve", "--project", "demo", "--session", str(session_id)) == 2
    assert "features" in capsys.readouterr().err.lower()


def test_untrusted_request_is_blocked_and_resumed(
    home: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    capsys.readouterr()
    assert (
        run(
            home,
            "new",
            "--project",
            "demo",
            "--request",
            "issue body",
            "--source",
            "github",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["stage"] == "blocked_human"
    session_id = payload["session_id"]
    assert (
        run(
            home,
            "resume",
            "--project",
            "demo",
            "--session",
            str(session_id),
            "--stage",
            "spec_drafted",
            "--reason",
            "reviewed issue",
        )
        == 0
    )
    resumed = json.loads(capsys.readouterr().out)
    assert resumed["stage"] == "spec_drafted"
    assert resumed["blocked_reason"] is None


def test_new_rejects_ambiguous_request(home: Path, repo: Path) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    assert run(home, "new", "--project", "demo", "--request", "x", "--request-file", "y") == 2
    assert run(home, "new", "--project", "demo") == 2


def test_trusted_flag_rejected_for_untrusted_source(home: Path, repo: Path) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    assert (
        run(
            home,
            "new",
            "--project",
            "demo",
            "--request",
            "issue",
            "--source",
            "github",
            "--trusted",
        )
        == 2
    )


def test_project_init_requires_existing_repo(home: Path, tmp_path: Path) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(tmp_path / "nope")) == 2


def test_resume_rejects_invalid_source_stage(
    home: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(home, "project", "init", "--slug", "demo", "--repo", str(repo)) == 0
    capsys.readouterr()
    assert run(home, "new", "--project", "demo", "--request", "Do it") == 0
    session_id = json.loads(capsys.readouterr().out)["session_id"]
    assert (
        run(
            home,
            "resume",
            "--project",
            "demo",
            "--session",
            str(session_id),
            "--stage",
            "spec_drafted",
        )
        == 2
    )
