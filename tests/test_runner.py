from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from dungeory.config import ModelTarget
from dungeory.runners.base import RunConstraints, RunRequest
from dungeory.runners.hermes import HermesRunner, extract_result, parse_stream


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


def make_script(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def test_runner_writes_provider_env_and_transcript(tmp_path: Path) -> None:
    script = make_script(
        tmp_path / "hermes",
        'printf "%s\\n" \'{"type": "system", "subtype": "init"}\'\n'
        'printf "%s\\n" \'{"type": "result", "exit_code": 0, "tokens": {"total": 1}}\'\n'
        'printf "session_id: test\\n" >&2\n',
    )
    dungeory_home = tmp_path / "dungeory"
    dungeory_home.mkdir()
    (dungeory_home / ".env").write_text(
        "OPENCODE_GO_API_KEY=dummy-key\n", encoding="utf-8"
    )
    profile_root = tmp_path / "session" / "hermes"
    cwd = tmp_path / "worktree"
    cwd.mkdir()
    runner = HermesRunner(
        profile_root=profile_root,
        dungeory_home=dungeory_home,
        hermes_bin=str(script),
        transcript_root=tmp_path / "session" / "transcripts",
    )
    request = RunRequest(
        role="builder",
        provider="opencode-go",
        model="some-model",
        toolsets="file,terminal",
        prompt="do the thing",
        cwd=cwd,
        constraints=RunConstraints(max_turns=3, run_budget_s=30, timeout_s=30),
    )
    result = runner.run(request)
    assert result.exit_code == 0
    assert result.provider == "opencode-go"
    assert result.model == "some-model"
    assert len(result.attempts) == 1
    assert result.events[-1]["type"] == "result"
    profile = profile_root / "builder"
    assert (profile / ".env").is_file()
    assert (profile / "config.yaml").is_file()
    assert (profile / "SOUL.md").is_file()
    assert os.stat(profile / ".env").st_mode & 0o777 == 0o600
    assert "dummy-key" not in result.stderr
    transcripts = list(
        (tmp_path / "session" / "transcripts" / "builder").glob("*-stdout.jsonl")
    )
    assert len(transcripts) == 1


def test_runner_falls_back_to_second_provider(tmp_path: Path) -> None:
    script = make_script(
        tmp_path / "hermes",
        'provider=""\n'
        'while [ $# -gt 0 ]; do\n'
        '  case "$1" in\n'
        '    --provider) provider="$2"; shift 2 ;;\n'
        '    *) shift ;;\n'
        '  esac\n'
        'done\n'
        'if [ "$provider" = "anthropic" ]; then\n'
        '  printf "%s\\n" \'{"type": "result", "exit_code": 1, "text": ""}\'\n'
        'else\n'
        '  printf "%s\\n" \'{"type": "result", "exit_code": 0, "text": "OK"}\'\n'
        'fi\n',
    )
    dungeory_home = tmp_path / "dungeory"
    dungeory_home.mkdir()
    (dungeory_home / ".env").write_text(
        "ANTHROPIC_API_KEY=a\nOPENAI_API_KEY=o\n", encoding="utf-8"
    )
    cwd = tmp_path / "worktree"
    cwd.mkdir()
    runner = HermesRunner(
        profile_root=tmp_path / "profiles",
        dungeory_home=dungeory_home,
        hermes_bin=str(script),
        transcript_root=tmp_path / "transcripts",
    )
    request = RunRequest(
        role="builder",
        provider="anthropic",
        model="claude",
        fallbacks=(ModelTarget(provider="openai", model="gpt"),),
        toolsets="none",
        prompt="x",
        cwd=cwd,
        constraints=RunConstraints(max_turns=1, run_budget_s=30, timeout_s=30),
    )
    result = runner.run(request)
    assert result.exit_code == 0
    assert result.provider == "openai"
    assert result.model == "gpt"
    assert [attempt["exit_code"] for attempt in result.attempts] == [1, 0]
    profile_env = (tmp_path / "profiles" / "builder" / ".env").read_text(encoding="utf-8")
    assert "ANTHROPIC_API_KEY=a" in profile_env
    assert "OPENAI_API_KEY=o" in profile_env
