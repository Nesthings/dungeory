from __future__ import annotations

from pathlib import Path

import pytest

from dungeory.config import RoleModel, RolesConfig
from dungeory.errors import DungeoryError
from dungeory.runners.base import RunConstraints, RunRequest
from dungeory.runners.router import RunnerRouter, normalize_role
from dungeory.schemas import RunResult


class NamedBackend:
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[RunRequest] = []

    def run(self, request: RunRequest) -> RunResult:
        self.calls.append(request)
        return RunResult(role=request.role, exit_code=0, duration_s=0.0)


def request(role: str) -> RunRequest:
    return RunRequest(
        role=role,
        provider="opencode-go",
        model="glm-5.3",
        toolsets="none",
        prompt="x",
        cwd=Path("."),
        constraints=RunConstraints(max_turns=1, run_budget_s=30, timeout_s=30),
    )


def test_router_dispatches_per_role() -> None:
    roles = RolesConfig(
        builder=RoleModel(provider="opencode-go", model="builder", backend="opencode"),
        code=RoleModel(provider="opencode-go", model="reviewer", backend="hermes"),
    )
    hermes = NamedBackend("hermes")
    opencode = NamedBackend("opencode")
    router = RunnerRouter(
        backends={"hermes": hermes, "opencode": opencode},
        roles=roles,
    )
    assert router.run(request("builder")).backend == "opencode"
    assert router.run(request("code")).backend == "hermes"
    assert [call.role for call in opencode.calls] == ["builder"]
    assert [call.role for call in hermes.calls] == ["code"]


def test_router_normalizes_roles_and_aliases() -> None:
    roles = RolesConfig(
        spec_writer=RoleModel(
            provider="opencode-go", model="spec", backend="opencode"
        ),
        code=RoleModel(provider="opencode-go", model="code", backend="hermes"),
    )
    hermes = NamedBackend("hermes")
    opencode = NamedBackend("opencode")
    router = RunnerRouter(
        backends={"hermes": hermes, "opencode": opencode},
        roles=roles,
    )
    router.run(request("spec-writer"))
    router.run(request("reviewer"))
    assert len(opencode.calls) == 1
    assert len(hermes.calls) == 1
    assert normalize_role("spec-writer") == "spec_writer"
    assert normalize_role("reviewer") == "code"


def test_router_rejects_unregistered_backend() -> None:
    roles = RolesConfig(
        builder=RoleModel(provider="opencode-go", model="x", backend="opencode"),
    )
    router = RunnerRouter(backends={"hermes": NamedBackend("hermes")}, roles=roles)
    with pytest.raises(DungeoryError, match="not registered"):
        router.run(request("builder"))
