from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from pydantic import BaseModel, Field

from dungeory.config import Commands

MAX_OUTPUT = 20_000
SECRET_MARKERS = ("TOKEN", "KEY", "SECRET", "PASSWORD", "CREDENTIAL", "PASSWD")
SECRET_PREFIXES = ("DUNGEORY_", "OPENCODE_", "HERMES_")


class CommandResult(BaseModel):
    name: str
    command: str
    exit_code: int
    duration_s: float = Field(ge=0)
    timed_out: bool = False
    stdout: str = ""
    stderr: str = ""


class CIResult(BaseModel):
    ok: bool
    duration_s: float = Field(ge=0)
    results: list[CommandResult] = Field(default_factory=list)

    @property
    def failed_commands(self) -> list[str]:
        return [result.name for result in self.results if result.exit_code != 0]


def _sanitized_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if any(marker in upper for marker in SECRET_MARKERS):
            continue
        if upper.startswith(SECRET_PREFIXES):
            continue
        if upper in {"SSH_AUTH_SOCK", "GIT_ASKPASS"}:
            continue
        env[key] = value
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["CI"] = "1"
    return env


def _text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + f"\n[truncated at {MAX_OUTPUT} characters]"


def run_ci(
    worktree: Path,
    commands: Commands,
    *,
    timeout_s: int = 600,
) -> CIResult:
    started = time.monotonic()
    results: list[CommandResult] = []
    env = _sanitized_env()
    for name, command in commands.model_dump().items():
        command = command.strip()
        if not command:
            continue
        command_started = time.monotonic()
        timed_out = False
        try:
            completed = subprocess.run(
                command,
                shell=True,
                cwd=worktree,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            exit_code = completed.returncode
            stdout = _text(completed.stdout)
            stderr = _text(completed.stderr)
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = -1
            stdout = _text(exc.stdout)
            stderr = _text(exc.stderr) + f"\n[timeout after {timeout_s}s]"
        results.append(
            CommandResult(
                name=name,
                command=command,
                exit_code=exit_code,
                duration_s=round(time.monotonic() - command_started, 2),
                timed_out=timed_out,
                stdout=_truncate(stdout),
                stderr=_truncate(stderr),
            )
        )
        if exit_code != 0:
            break
    return CIResult(
        ok=all(result.exit_code == 0 for result in results),
        duration_s=round(time.monotonic() - started, 2),
        results=results,
    )
