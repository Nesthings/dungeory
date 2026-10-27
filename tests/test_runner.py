from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from factory.errors import ConfigError
from factory.runners.base import RunConstraints, RunRequest
from factory.runners.hermes import (
    HermesRunner,
    extract_result,
    load_provider_key,
    parse_stream,
)


def test_parse_stream_and_result() -> None:
    output = "\n".join(
        [
            json.dumps({"type": "system", "subtype": "init"}),
            "not json",
            json.dumps({"type": "text", "text": "OK"}),
            json.dumps({"type": "result", "exit_code": 0, "text": "OK"}),
        ]
    )
    events = parse_stream(output)
    assert [event["type"] for event in events] == ["system", "text", "result"]
    assert extract_result(events) == {"type": "result", "exit_code": 0, "text": "OK"}


def test_load_provider_key_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "dummy")
    assert load_provider_key() == "dummy"


def test_load_provider_key_from_explicit_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    home = tmp_path / "factory"
    home.mkdir()
    (home / ".env").write_text("OPENCODE_GO_API_KEY=dummy-home\n", encoding="utf-8")
    assert load_provider_key(home) == "dummy-home"


def test_load_provider_key_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    with pytest.raises(ConfigError, match="OPENCODE_GO_API_KEY"):
        load_provider_key()


def make_script(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def test_runner_invokes_binary_and_writes_transcript(tmp_path: Path) -> None:
    script = make_script(
        tmp_path / "hermes",
        'printf "%s\\n" \'{"type": "system", "subtype": "init"}\'\n'
        'printf "%s\\n" \'{"type": "result", "exit_code": 0, "tokens": {"total": 1}}\'\n'
        'printf "session_id: test\\n" >&2\n',
    )
    profile_root = tmp_path / "session" / "hermes"
    cwd = tmp_path / "worktree"
    cwd.mkdir()
    runner = HermesRunner(
        profile_root=profile_root,
        api_key="dummy-key",
        hermes_bin=str(script),
        transcript_root=tmp_path / "session" / "transcripts",
    )
    request = RunRequest(
        role="builder",
        model="some-model",
        toolsets="file,terminal",
        prompt="do the thing",
        cwd=cwd,
        constraints=RunConstraints(max_turns=3, run_budget_s=30, timeout_s=30),
    )
    result = runner.run(request)
    assert result.exit_code == 0
    assert result.events[-1]["type"] == "result"
    profile = profile_root / "builder"
    assert (profile / ".env").is_file()
    assert (profile / "config.yaml").is_file()
    assert (profile / "SOUL.md").is_file()
    assert os.stat(profile / ".env").st_mode & 0o777 == 0o600
    transcripts = list((tmp_path / "session" / "transcripts" / "builder").glob("*-stdout.jsonl"))
    assert len(transcripts) == 1
    assert "dummy-key" not in result.stderr
