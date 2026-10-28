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

from dungeory.config import ModelTarget
from dungeory.credentials import load_provider_env, write_profile_env
from dungeory.fs import write_atomic
from dungeory.runners.base import RunRequest
from dungeory.schemas import RunResult

ROLE_SOUL = {
    "gatekeeper": (
        "You are The Gatekeeper of DUNGEORY. Turn the user request into a clear, "
        "actionable brief. Do not write code."
    ),
    "spec-writer": (
        "You are DUNGEORY Spec Writer. Split requests into small FDD features with "
        "acceptance tests. Write only features.json and specs/*.md. Never edit code."
    ),
    "builder": (
        "You are DUNGEORY Builder. Implement the approved features in the current git "
        "worktree. Follow the Brain. Run the project tests. Never commit and never edit "
        "the brain/ directory."
    ),
    "security": (
        "You are DUNGEORY security reviewer. Report only blocking security findings "
        "with file and line references."
    ),
    "ux": (
        "You are DUNGEORY UX reviewer. Review flows and screenshots for blocking "
        "usability problems."
    ),
    "ui": (
        "You are DUNGEORY UI reviewer. Review rendered screenshots for blocking "
        "visual and accessibility problems."
    ),
    "code": (
        "You are DUNGEORY code reviewer. Read the provided diff and spec, report only "
        "blocking findings, and return the requested JSON. You have no tools."
    ),
}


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


def _safe_name(value: str) -> str:
    return "".join(char if char.isalnum() or char in "._-" else "-" for char in value)


class HermesRunner:
    def __init__(
        self,
        *,
        profile_root: Path,
        dungeory_home: Path | None = None,
        hermes_bin: str | None = None,
        transcript_root: Path | None = None,
    ) -> None:
        self.profile_root = profile_root
        self.dungeory_home = dungeory_home
        self.hermes_bin = hermes_bin or shutil.which("hermes") or "hermes"
        self.transcript_root = transcript_root or profile_root.parent / "transcripts"

    def profile_dir(self, role: str) -> Path:
        return self.profile_root / _safe_name(role)

    @staticmethod
    def targets(request: RunRequest) -> list[ModelTarget]:
        chain = [ModelTarget(provider=request.provider, model=request.model)]
        chain.extend(request.fallbacks)
        unique: list[ModelTarget] = []
        for target in chain:
            if target not in unique:
                unique.append(target)
        return unique

    def _ensure_profile(
        self,
        role: str,
        primary: ModelTarget,
        provider_env: dict[str, str],
    ) -> Path:
        profile = self.profile_dir(role)
        (profile / "home").mkdir(parents=True, exist_ok=True)
        write_profile_env(profile, provider_env)
        config = (
            "model:\n"
            f'  provider: "{primary.provider}"\n'
            f'  default: "{primary.model}"\n'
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
        provider: str,
        model: str,
    ) -> list[str]:
        return [
            self.hermes_bin,
            "chat",
            "--oneshot",
            "-Q",
            "--query-file",
            str(prompt_path),
            "--provider",
            provider,
            "--model",
            model,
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

    def _run_target(
        self,
        request: RunRequest,
        *,
        prompt_path: Path,
        profile: Path,
        target: ModelTarget,
        attempt: int,
    ) -> tuple[int, float, list[dict[str, Any]], str, bool]:
        command = self.build_command(
            request,
            prompt_path=prompt_path,
            provider=target.provider,
            model=target.model,
        )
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
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        stem = f"{stamp}-{attempt}-{_safe_name(target.provider)}-{_safe_name(target.model)}"
        run_dir = self.transcript_root / request.role
        run_dir.mkdir(parents=True, exist_ok=True)
        write_atomic(run_dir / f"{stem}-stdout.jsonl", stdout)
        write_atomic(run_dir / f"{stem}-stderr.log", stderr)
        events = parse_stream(stdout)
        result = extract_result(events)
        exit_code = process.returncode
        if timed_out:
            exit_code = -1
        elif result is not None and isinstance(result.get("exit_code"), int):
            exit_code = int(result["exit_code"])
        return exit_code, duration, events, stderr, timed_out

    def run(self, request: RunRequest) -> RunResult:
        targets = self.targets(request)
        if not targets:
            raise ValueError("request has no model targets")
        provider_env = load_provider_env(
            [target.provider for target in targets],
            self.dungeory_home,
        )
        profile = self._ensure_profile(request.role, targets[0], provider_env)
        run_dir = self.transcript_root / request.role
        run_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        prompt_path = run_dir / f"{stamp}-prompt.md"
        write_atomic(prompt_path, request.prompt)

        attempts: list[dict[str, Any]] = []
        last_exit = 1
        last_events: list[dict[str, Any]] = []
        last_stderr = ""
        last_target = targets[-1]
        total = 0.0
        for index, target in enumerate(targets, start=1):
            exit_code, duration, events, stderr, timed_out = self._run_target(
                request,
                prompt_path=prompt_path,
                profile=profile,
                target=target,
                attempt=index,
            )
            total += duration
            attempts.append(
                {
                    "attempt": index,
                    "provider": target.provider,
                    "model": target.model,
                    "exit_code": exit_code,
                    "duration_s": duration,
                    "timed_out": timed_out,
                    "stderr_tail": stderr.strip().splitlines()[-5:],
                }
            )
            last_exit = exit_code
            last_events = events
            last_stderr = stderr
            last_target = target
            if exit_code == 0:
                break
        result_event = extract_result(last_events)
        text = (
            str(result_event.get("text", ""))
            if result_event is not None
            else None
        )
        return RunResult(
            role=request.role,
            exit_code=last_exit,
            duration_s=round(total, 2),
            events=last_events,
            stderr=last_stderr[-8000:],
            artifacts=[],
            text=text,
            provider=last_target.provider,
            model=last_target.model,
            backend="hermes",
            attempts=attempts,
        )
