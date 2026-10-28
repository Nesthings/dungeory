from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from dungeory.config import ModelTarget, RoleModel, RolesConfig
from dungeory.runners.base import RunConstraints, RunRequest
from dungeory.runners.opencode import OpenCodeRunner, agent_config, agent_name, parse_events


def make_script(path: Path) -> Path:
    body = """#!/bin/sh
LOG="$0.log"
printf '%s\\n' "$*" >> "$LOG"
model=""
while [ $# -gt 0 ]; do
  case "$1" in
    --model) model="$2"; shift 2 ;;
    *) shift ;;
  esac
done
cat > /dev/null
if [ "$model" = "bad/bad-model" ]; then
  printf '%s\\n' '{"type":"text","part":{"text":"boom"}}'
  exit 1
fi
printf '%s\\n' '{"type":"text","part":{"text":"OK"}}'
printf '%s\\n' '{"type":"step_finish","part":{"tokens":{"total":3}}}'
"""
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def make_roles() -> RolesConfig:
    return RolesConfig(
        builder=RoleModel(
            provider="opencode-go",
            model="builder-model",
            backend="opencode",
            permissions=["read", "edit", "bash"],
        ),
        code=RoleModel(provider="opencode-go", model="code-model", backend="opencode"),
    )


def make_runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[OpenCodeRunner, Path]:
    home = tmp_path / "home"
    auth = home / ".local" / "share" / "opencode" / "auth.json"
    auth.parent.mkdir(parents=True)
    auth.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    script = make_script(tmp_path / "fake-opencode")
    runner = OpenCodeRunner(
        config_root=tmp_path / "config",
        data_root=tmp_path / "data",
        state_root=tmp_path / "state",
        roles=make_roles(),
        opencode_bin=str(script),
        transcript_root=tmp_path / "transcripts",
    )
    return runner, script


def request(role: str = "builder", **kwargs: object) -> RunRequest:
    values: dict[str, object] = {
        "role": role,
        "provider": "opencode-go",
        "model": "builder-model",
        "toolsets": "none",
        "prompt": "review this",
        "cwd": Path("."),
        "constraints": RunConstraints(max_turns=1, run_budget_s=30, timeout_s=30),
    }
    values.update(kwargs)
    return RunRequest(**values)  # type: ignore[arg-type]


def test_agent_config_uses_permissions_and_deny_by_default() -> None:
    config = agent_config(make_roles())
    builder = config["agent"][agent_name("builder")]
    code = config["agent"][agent_name("code")]
    assert builder["permission"]["read"] == "allow"
    assert builder["permission"]["edit"] == "allow"
    assert builder["permission"]["webfetch"] == "deny"
    assert code["permission"] == "deny"


def test_parse_events() -> None:
    events, text, metadata = parse_events(
        "\n".join(
            [
                '{"type":"text","part":{"text":"hello"}}',
                '{"type":"step_finish","part":{"tokens":{"total":4},"cost":0.2},"sessionID":"ses_1"}',
            ]
        )
    )
    assert len(events) == 2
    assert text == "hello"
    assert metadata["tokens"]["total"] == 4
    assert metadata["session_id"] == "ses_1"


def test_runner_uses_agent_model_and_stdin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, script = make_runner(tmp_path, monkeypatch)
    result = runner.run(request())
    assert result.exit_code == 0
    assert result.backend == "opencode"
    assert result.text == "OK"
    assert result.provider == "opencode-go"
    assert result.model == "builder-model"
    assert result.attempts[0]["tokens"]["total"] == 3
    log = Path(str(script) + ".log").read_text(encoding="utf-8")
    assert "--agent dungeory-builder" in log
    assert "--model opencode-go/builder-model" in log
    transcripts = list(
        (tmp_path / "transcripts" / "builder").glob("*-stdout.jsonl")
    )
    assert len(transcripts) == 1
    config = json.loads(
        (tmp_path / "config" / "opencode" / "opencode.json").read_text(
            encoding="utf-8"
        )
    )
    assert config["agent"][agent_name("builder")]["permission"]["bash"] == "allow"
    assert config["agent"][agent_name("code")]["permission"] == "deny"


def test_runner_falls_back_to_next_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, _script = make_runner(tmp_path, monkeypatch)
    result = runner.run(
        request(
            provider="bad",
            model="bad-model",
            fallbacks=(ModelTarget(provider="opencode-go", model="good-model"),),
        )
    )
    assert result.exit_code == 0
    assert result.model == "good-model"
    assert [attempt["exit_code"] for attempt in result.attempts] == [1, 0]
