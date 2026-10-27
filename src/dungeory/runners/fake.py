from __future__ import annotations

from dataclasses import dataclass, field

from dungeory.runners.base import RunRequest
from dungeory.schemas import RunResult


@dataclass
class FakeRunner:
    results: dict[str, RunResult] = field(default_factory=dict)
    calls: list[RunRequest] = field(default_factory=list)

    def run(self, request: RunRequest) -> RunResult:
        self.calls.append(request)
        result = self.results.get(request.role)
        if result is not None:
            return result
        return RunResult(role=request.role, exit_code=0, duration_s=0.0)
