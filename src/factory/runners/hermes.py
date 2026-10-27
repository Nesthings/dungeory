from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from factory.errors import ConfigError
from factory.fs import write_atomic
from factory.runners.base import RunRequest
from factory.schemas import RunResult

HERMES_PROVIDER = "opencode-go"

ROLE_SOUL = {
    "spec-writer": (
        "You are the factory Spec Writer. Split requests into small FDD features with "
        "acceptance tests. Write only features.json and specs/*.md. Never edit code."
    ),
    "builder": (
        "You are the factory Builder. Implement the approved features in the current git "
        "worktree. Follow the Brain. Run the project tests. Never commit and never edit "
        "the brain/ directory."
    ),
    "reviewer": (
        "You are the factory code reviewer. Read the provided diff and spec, report only "
        "blocking findings, and return the requested JSON. You have no tools."
    ),
}


def load_provider_key(factory_home: Path | None = None) -> str:
    key = os.environ.get("OPENCODE_GO_API_KEY", "").strip()
    if key:
        return key
    candidates = []
    if factory_home is not None:
        candidates.append(factory_home / ".env")
    candidates.append(Path.home() / ".hermes" / ".env")
    for path in candidates:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("OPENCODE_GO_API_KEY="):
                value = line.split("=", 1)[1].strip().strip("\"'")
                if value:
                    return value
    raise ConfigError(
        "OPENCODE_GO_API_KEY is not set and was not found in ~/.hermes/.env"
    )


def parse_stream(output: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def extract_result(events: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    for event in reversed(events):
        if event.get("type") == "result":
            return cast(dict[str, Any], event)
    return None


class HermesRunner:
    def __init__(
        self,
        *,
        profile_root: Path,
        api_key: str,
        provider: str = HERMES_PROVIDER,
        hermes_bin: str | None = None,
        transcript_root: Path | None = None,
    ) -> None:
        self.profile_root = profile_root
        self.api_key = api_key
        self.provider = provider
        self.hermes_bin = hermes_bin or shutil.which("hermes") or "hermes"
        self.transcript_root = transcript_root or profile_root.parent / "transcripts"

    def profile_dir(self, role: str) -> Path:
        safe = role.replace("/", "-")
        return self.profile_root / safe

    def _ensure_profile(self, role: str, model: str) -> Path:
        profile = self.profile_dir(role)
        (profile / "home").mkdir(parents=True, exist_ok=True)
        write_atomic(profile / ".env", f"OPENCODE_GO_API_KEY={self.api_key}\n")
        config = (
            "model:\n"
            f'  provider: "{self.provider}"\n'
            f'  default: "{model}"\n'
            "terminal:\n"
            '  home_mode: "profile"\n'
        )
        write_atomic(profile / "config.yaml", config)
        soul = profile / "SOUL.md"
        if not soul.exists() and role in ROLE_SOUL:
            write_atomic(soul, ROLE_SOUL[role] + "\n")
        return profile

    def _environment(self, profile: Path) -> dict[str, str]:
        home = profile / "home"
        return {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "TERM": "dumb",
            "NO_COLOR": "1",
            "TZ": "UTC",
            "SHELL": "/bin/bash",
            "HERMES_HOME": str(profile),
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
        }

    def build_command(
        self,
        request: RunRequest,
        *,
        prompt_path: Path,
    ) -> list[str]:
        return [
            self.hermes_bin,
            "chat",
            "--oneshot",
            "-Q",
            "--query-file",
            str(prompt_path),
            "--provider",
            self.provider,
            "--model",
            request.model,
            "--toolsets",
            request.toolsets,
            "--max-turns",
            str(request.constraints.max_turns),
            "--run-budget",
            str(request.constraints.run_budget_s),
            "--format",
            "stream-json",
            "--in",
            str(request.cwd),
        ]

    def run(self, request: RunRequest) -> RunResult:
        profile = self._ensure_profile(request.role, request.model)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        run_dir = self.transcript_root / request.role
        run_dir.mkdir(parents=True, exist_ok=True)
        prompt_path = run_dir / f"{stamp}-prompt.md"
        write_atomic(prompt_path, request.prompt)
        command = self.build_command(request, prompt_path=prompt_path)
        env = self._environment(profile)
        started = time.monotonic()
        timed_out = False
        process = subprocess.Popen(
            command,
            cwd=request.cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = process.communicate(timeout=request.constraints.timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            stdout, stderr = process.communicate()
        duration = round(time.monotonic() - started, 2)
        write_atomic(run_dir / f"{stamp}-stdout.jsonl", stdout)
        write_atomic(run_dir / f"{stamp}-stderr.log", stderr)
        events = parse_stream(stdout)
        result = extract_result(events)
        exit_code = process.returncode
        if timed_out:
            exit_code = -1
        elif result is not None and isinstance(result.get("exit_code"), int):
            exit_code = int(result["exit_code"])
        return RunResult(
            role=request.role,
            exit_code=exit_code,
            duration_s=duration,
            events=events,
            stderr=stderr[-8000:],
            artifacts=[],
        )
