from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dungeory.config import ModelTarget
from dungeory.schemas import RunResult


@dataclass(frozen=True)
class RunConstraints:
    max_turns: int
    run_budget_s: int
    timeout_s: int


@dataclass(frozen=True)
class RunRequest:
    role: str
    model: str
    toolsets: str
    prompt: str
    cwd: Path
    constraints: RunConstraints
    provider: str = "opencode-go"
    fallbacks: tuple[ModelTarget, ...] = ()
    permissions: tuple[str, ...] = ()


class AgentRunner(Protocol):
    def run(self, request: RunRequest) -> RunResult: ...
