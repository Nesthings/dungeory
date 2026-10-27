from __future__ import annotations

import json
from pathlib import Path

import pytest

from dungeory.cli import main
from dungeory.config import ProjectConfig
from dungeory.runners.base import RunRequest
from dungeory.schemas import RunResult
from dungeory.store import SessionStore


def run(home: Path, *args: str) -> int:
    return main(["--home", str(home), *args])


class FakeProbe:
    def __init__(self) -> None:
        self.calls: list[RunRequest] = []

    def run(self, request: RunRequest) -> RunResult:
        self.calls.append(request)
        return RunResult(
            role=request.role,
            exit_code=0,
            duration_s=0.1,
            provider=request.provider,
            model=request.model,
            attempts=[
                {
                    "attempt": 1,
                    "provider": request.provider,
                    "model": request.model,
                    "exit_code": 0,
                }
            ],
        )


def test_providers_list(
    home: Path,
    store: SessionStore,
    sandbox_project: ProjectConfig,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(home, "providers", "list", "--project", "sandbox") == 0
    payload = json.loads(capsys.readouterr().out)
    roles = {item["role"]: item for item in payload["roles"]}
    assert roles["builder"]["provider"] == "opencode-go"
    assert roles["builder"]["model"] == "deepseek-v4-pro"
    assert roles["code"]["model"] == "glm-5.3"
    assert roles["approver"]["provider"] == "deterministic"


def test_providers_check_uses_runner(
    home: Path,
    store: SessionStore,
    sandbox_project: ProjectConfig,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "dummy")
    probe = FakeProbe()
    monkeypatch.setattr("dungeory.cli._make_probe_runner", lambda store: probe)
    assert (
        run(
            home,
            "providers",
            "check",
            "--project",
            "sandbox",
            "--role",
            "builder",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["results"][0]["ok"] is True
    assert payload["results"][0]["model"] == "deepseek-v4-pro"
    assert len(probe.calls) == 1
    assert probe.calls[0].provider == "opencode-go"


def test_providers_check_reports_missing_key(
    home: Path,
    store: SessionStore,
    sandbox_project: ProjectConfig,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = sandbox_project.model_copy(deep=True)
    project.roles.builder.provider = "anthropic"
    project.roles.builder.model = "claude"
    store.create_project(project, overwrite=True)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(Path, "home", lambda: home.parent / "empty-home")
    assert (
        run(
            home,
            "providers",
            "check",
            "--project",
            "sandbox",
            "--role",
            "builder",
        )
        == 1
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["results"][0]["ok"] is False
    assert "falta" in payload["results"][0]["error"]
