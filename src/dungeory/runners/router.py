from __future__ import annotations

from dungeory.config import RolesConfig
from dungeory.errors import DungeoryError
from dungeory.runners.base import AgentRunner, RunRequest
from dungeory.schemas import RunResult

ROLE_ALIASES = {"reviewer": "code"}


def normalize_role(role: str) -> str:
    return ROLE_ALIASES.get(role, role.replace("-", "_"))


def role_backends(roles: RolesConfig) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for name in type(roles).model_fields:
        role_model = getattr(roles, name)
        mapping[name] = role_model.backend
    return mapping


class RunnerRouter:
    def __init__(
        self,
        *,
        backends: dict[str, AgentRunner],
        roles: RolesConfig,
    ) -> None:
        self.backends = backends
        self.role_backends = role_backends(roles)

    def backend_for(self, role: str) -> str:
        key = normalize_role(role)
        return self.role_backends.get(key, "hermes")

    def run(self, request: RunRequest) -> RunResult:
        backend_name = self.backend_for(request.role)
        backend = self.backends.get(backend_name)
        if backend is None:
            raise DungeoryError(
                f"backend {backend_name!r} for role {request.role!r} is not registered"
            )
        result = backend.run(request)
        if result.backend is None:
            result = result.model_copy(update={"backend": backend_name})
        return result
