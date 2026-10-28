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
from typing import Any

from dungeory.config import ModelTarget, RolesConfig
from dungeory.errors import ConfigError
from dungeory.fs import write_atomic, write_json
from dungeory.runners.base import RunRequest
from dungeory.schemas import RunResult

OPENCODE_PERMISSIONS = (
    "read",
    "edit",
    "glob",
    "grep",
    "list",
    "bash",
    "task",
    "external_directory",
    "todowrite",
    "question",
    "webfetch",
    "websearch",
    "lsp",
    "doom_loop",
    "skill",
)


def agent_name(role: str) -> str:
    return "dungeory-" + role.replace("_", "-")


def _agent_permissions(permissions: Sequence[str]) -> Any:
    if not permissions:
        return "deny"
    rules = {name: "deny" for name in OPENCODE_PERMISSIONS}
    for permission in permissions:
        if permission in rules:
            rules[permission] = "allow"
    return rules


def agent_config(roles: RolesConfig) -> dict[str, Any]:
    agents: dict[str, Any] = {}
    for name in type(roles).model_fields:
        role = getattr(roles, name)
        if role.provider == "deterministic":
            continue
        agents[agent_name(name)] = {
            "description": f"DUNGEORY {name.replace('_', ' ')}",
            "mode": "primary",
            "permission": _agent_permissions(role.permissions),
        }
    return {
        "$schema": "https://opencode.ai/config.json",
        "agent": agents,
    }


def parse_events(stdout: str) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
    events: list[dict[str, Any]] = []
    texts: list[str] = []
    metadata: dict[str, Any] = {}
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        events.append(event)
        part = event.get("part") or {}
        if event.get("type") == "text" and isinstance(part.get("text"), str):
            texts.append(part["text"])
        if event.get("type") == "step_finish":
            if "tokens" in part:
                metadata["tokens"] = part["tokens"]
            if "cost" in part:
                metadata["cost"] = part["cost"]
        if isinstance(event.get("sessionID"), str):
            metadata["session_id"] = event["sessionID"]
    return events, "".join(texts).strip(), metadata


class OpenCodeRunner:
    def __init__(
        self,
        *,
        config_root: Path,
        data_root: Path,
        state_root: Path,
        roles: RolesConfig,
        opencode_bin: str | None = None,
        transcript_root: Path | None = None,
    ) -> None:
        self.config_root = config_root
        self.data_root = data_root
        self.state_root = state_root
        self.roles = roles
        self.opencode_bin = opencode_bin or shutil.which("opencode") or "opencode"
        self.transcript_root = transcript_root or data_root.parent / "transcripts"
        self._write_config()

    def _write_config(self) -> None:
        target = self.config_root / "opencode" / "opencode.json"
        write_json(target, agent_config(self.roles))

    def _role_dir(self, role: str) -> Path:
        key = role.replace("-", "_")
        return self.data_root / key

    def _environment(self, role: str) -> dict[str, str]:
        role_dir = self._role_dir(role)
        data_home = role_dir / "data"
        state_home = role_dir / "state"
        (data_home / "opencode").mkdir(parents=True, exist_ok=True)
        state_home.mkdir(parents=True, exist_ok=True)
        auth_source = Path.home() / ".local" / "share" / "opencode" / "auth.json"
        auth_target = data_home / "opencode" / "auth.json"
        if not auth_target.exists():
            if not auth_source.is_file():
                raise ConfigError(
                    "OpenCode auth.json not found; run `opencode providers` first"
                )
            shutil.copy2(auth_source, auth_target)
            os.chmod(auth_target, 0o600)
        return {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "TERM": "dumb",
            "NO_COLOR": "1",
            "TZ": "UTC",
            "SHELL": "/bin/bash",
            "XDG_CONFIG_HOME": str(self.config_root),
            "XDG_DATA_HOME": str(data_home),
            "XDG_STATE_HOME": str(state_home),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
        }

    def build_command(
        self,
        request: RunRequest,
        *,
        target: ModelTarget,
    ) -> list[str]:
        return [
            self.opencode_bin,
            "run",
            "--format",
            "json",
            "--agent",
            agent_name(request.role.replace("-", "_")),
            "--model",
            f"{target.provider}/{target.model}",
            "--dir",
            str(request.cwd),
        ]

    def _run_target(
        self,
        request: RunRequest,
        *,
        target: ModelTarget,
        attempt: int,
    ) -> tuple[int, float, list[dict[str, Any]], str, str, dict[str, Any], bool]:
        env = self._environment(request.role)
        command = self.build_command(request, target=target)
        started = time.monotonic()
        timed_out = False
        process = subprocess.Popen(
            command,
            cwd=request.cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = process.communicate(
                input=request.prompt,
                timeout=request.constraints.timeout_s,
            )
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            stdout, stderr = process.communicate()
        duration = round(time.monotonic() - started, 2)
        events, text, metadata = parse_events(stdout)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        stem = f"{stamp}-{attempt}-{target.provider}-{target.model}"
        stem = "".join(
            char if char.isalnum() or char in "._-" else "-" for char in stem
        )
        run_dir = self.transcript_root / request.role.replace("-", "_")
        run_dir.mkdir(parents=True, exist_ok=True)
        write_atomic(run_dir / f"{stem}-prompt.md", request.prompt)
        write_atomic(run_dir / f"{stem}-stdout.jsonl", stdout)
        write_atomic(run_dir / f"{stem}-stderr.log", stderr)
        exit_code = -1 if timed_out else process.returncode
        return exit_code, duration, events, text, stderr, metadata, timed_out

    def run(self, request: RunRequest) -> RunResult:
        chain: list[ModelTarget] = [
            ModelTarget(provider=request.provider, model=request.model),
            *request.fallbacks,
        ]
        unique: list[ModelTarget] = []
        for target in chain:
            if target not in unique:
                unique.append(target)
        attempts: list[dict[str, Any]] = []
        last_exit = 1
        last_events: list[dict[str, Any]] = []
        last_text = ""
        last_target = unique[-1]
        total = 0.0
        for index, target in enumerate(unique, start=1):
            exit_code, duration, events, _text, stderr, metadata, timed_out = (
                self._run_target(request, target=target, attempt=index)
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
                    "tokens": metadata.get("tokens"),
                    "cost": metadata.get("cost"),
                    "session_id": metadata.get("session_id"),
                    "stderr_tail": stderr.strip().splitlines()[-5:],
                }
            )
            last_exit = exit_code
            last_events = events
            last_text = _text
            last_target = target
            if exit_code == 0:
                break
        return RunResult(
            role=request.role,
            exit_code=last_exit,
            duration_s=round(total, 2),
            events=last_events,
            stderr="",
            artifacts=[],
            text=last_text,
            provider=last_target.provider,
            model=last_target.model,
            backend="opencode",
            attempts=attempts,
        )
