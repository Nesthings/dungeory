from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from factory.schemas import RunResult


@dataclass(frozen=True)
class RunConstraints:
    max_turns: int
    run_budget_s: int
    timeout_s: int


@dataclass(frozen=True)
class RunRequest:
    role: str
    prompt: str
    cwd: Path
    env: Mapping[str, str]
    constraints: RunConstraints


class AgentRunner(Protocol):
    def run(self, request: RunRequest) -> RunResult: ...
