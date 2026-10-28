from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from dungeory.errors import ConfigError

DEFAULT_PROVIDER = "opencode-go"
Backend = Literal["hermes", "opencode", "direct"]
ContextMode = Literal["fresh", "role-session"]

ROLE_DEFAULT_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "spec_writer": ("read", "glob", "grep", "edit"),
    "builder": ("read", "edit", "bash", "glob", "grep"),
}


def dungeory_home() -> Path:
    raw = os.environ.get("DUNGEORY_HOME")
    return Path(raw).expanduser().resolve() if raw else Path.home() / ".dungeory"


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_iterations: int = Field(default=3, ge=1, le=10)
    run_timeout_s: int = Field(default=900, ge=30)
    max_turns: int = Field(default=40, ge=1)
    run_budget_s: int = Field(default=600, ge=30)


class ModelConfig(BaseModel):
    """Legacy per-role model names, kept for migrating old project files."""

    model_config = ConfigDict(extra="forbid")

    default: str = "deepseek-v4.1-flash"
    spec_writer: str = "kimi-k3.1-pro"
    builder: str = "deepseek-v4-pro"
    reviewer: str = "glm-5.3"
    reviewer_secondary: str = "grok-4.7"

    @field_validator("*")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("model name cannot be empty")
        return value.strip()

    def for_role(self, role: str) -> str:
        key = role.replace("-", "_")
        if key in type(self).model_fields:
            value = getattr(self, key)
            if isinstance(value, str) and value:
                return value
        return self.default


class ModelTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = DEFAULT_PROVIDER
    model: str

    @field_validator("provider", "model")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("provider and model cannot be empty")
        return value.strip()


class RoleModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = DEFAULT_PROVIDER
    model: str
    fallbacks: list[ModelTarget] = Field(default_factory=list)
    backend: Backend = "hermes"
    context: ContextMode = "fresh"
    permissions: list[str] = Field(default_factory=list)
    max_turns: int | None = Field(default=None, ge=1)
    run_budget_s: int | None = Field(default=None, ge=30)
    timeout_s: int | None = Field(default=None, ge=30)

    @field_validator("provider", "model")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("provider and model cannot be empty")
        return value.strip()

    @field_validator("permissions")
    @classmethod
    def _permissions(cls, values: list[str]) -> list[str]:
        result: list[str] = []
        for value in values:
            cleaned = value.strip()
            if cleaned and cleaned not in result:
                result.append(cleaned)
        return result

    def targets(self) -> list[ModelTarget]:
        return [ModelTarget(provider=self.provider, model=self.model), *self.fallbacks]


def _role(
    provider: str,
    model: str,
    permissions: tuple[str, ...] = (),
) -> RoleModel:
    return RoleModel(provider=provider, model=model, permissions=list(permissions))


class RolesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gatekeeper: RoleModel = Field(
        default_factory=lambda: _role(DEFAULT_PROVIDER, "deepseek-v4.1-flash")
    )
    spec_writer: RoleModel = Field(
        default_factory=lambda: _role(
            DEFAULT_PROVIDER,
            "kimi-k3.1-pro",
            ROLE_DEFAULT_PERMISSIONS["spec_writer"],
        )
    )
    builder: RoleModel = Field(
        default_factory=lambda: _role(
            DEFAULT_PROVIDER,
            "deepseek-v4-pro",
            ROLE_DEFAULT_PERMISSIONS["builder"],
        )
    )
    security: RoleModel = Field(default_factory=lambda: _role(DEFAULT_PROVIDER, "glm-5.3"))
    ux: RoleModel = Field(default_factory=lambda: _role(DEFAULT_PROVIDER, "glm-5.3"))
    ui: RoleModel = Field(default_factory=lambda: _role(DEFAULT_PROVIDER, "glm-5.3"))
    code: RoleModel = Field(default_factory=lambda: _role(DEFAULT_PROVIDER, "glm-5.3"))
    approver: RoleModel = Field(default_factory=lambda: _role("deterministic", "rules"))
    reviewer_secondary: RoleModel = Field(
        default_factory=lambda: _role(DEFAULT_PROVIDER, "grok-4.7")
    )

    def for_role(self, role: str) -> RoleModel:
        key = role.replace("-", "_")
        if key in type(self).model_fields:
            value = getattr(self, key)
            if isinstance(value, RoleModel):
                return value
        return self.gatekeeper


class Commands(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test: str = ""
    lint: str = ""
    typecheck: str = ""
    build: str = ""


class TelegramConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chat_id: str | None = None
    topic_id: int | None = None


class GlobalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    roles: RolesConfig = Field(default_factory=RolesConfig)
    limits: Limits = Field(default_factory=Limits)
    models: ModelConfig = Field(default_factory=ModelConfig)


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str
    repo: Path
    base_branch: str = "main"
    github: str | None = None
    brain_dir: str = "brain"
    approval: Literal["pr", "direct"] = "pr"
    commands: Commands = Field(default_factory=Commands)
    roles: RolesConfig = Field(default_factory=RolesConfig)
    limits: Limits = Field(default_factory=Limits)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    models: ModelConfig = Field(default_factory=ModelConfig)

    @field_validator("slug")
    @classmethod
    def _valid_slug(cls, value: str) -> str:
        allowed = set("abcdefghijklmnopqrstuvwxyz0123456789_-")
        if not value or value[0] not in "abcdefghijklmnopqrstuvwxyz0123456789":
            raise ValueError("slug must start with a letter or digit")
        if any(char not in allowed for char in value):
            raise ValueError("slug may only contain lowercase letters, digits, '-' and '_'")
        return value

    @field_validator("base_branch")
    @classmethod
    def _valid_branch(cls, value: str) -> str:
        if not value.strip() or value.startswith("-") or " " in value:
            raise ValueError("invalid base branch")
        return value.strip()


class ResolvedSettings(BaseModel):
    roles: RolesConfig
    limits: Limits


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            payload = tomllib.load(handle)
    except FileNotFoundError as exc:
        raise ConfigError(f"configuration not found: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ConfigError(f"configuration must be a table: {path}")
    return payload


def _fill_global_role_permissions(payload: dict[str, Any]) -> dict[str, Any]:
    roles = payload.get("roles")
    if not isinstance(roles, dict):
        return payload
    for name, role in roles.items():
        if not isinstance(role, dict) or "permissions" in role:
            continue
        defaults = ROLE_DEFAULT_PERMISSIONS.get(name)
        if defaults is not None:
            role["permissions"] = list(defaults)
    return payload


def _migrate_legacy_models(payload: dict[str, Any]) -> dict[str, Any]:
    if "roles" in payload:
        return payload
    models = payload.get("models")
    if not isinstance(models, dict):
        return payload
    migrated: dict[str, Any] = {}
    if isinstance(models.get("default"), str):
        migrated["gatekeeper"] = {"provider": DEFAULT_PROVIDER, "model": models["default"]}
    if isinstance(models.get("spec_writer"), str):
        migrated["spec_writer"] = {
            "provider": DEFAULT_PROVIDER,
            "model": models["spec_writer"],
        }
    if isinstance(models.get("builder"), str):
        migrated["builder"] = {"provider": DEFAULT_PROVIDER, "model": models["builder"]}
    if isinstance(models.get("reviewer"), str):
        migrated["code"] = {"provider": DEFAULT_PROVIDER, "model": models["reviewer"]}
    if isinstance(models.get("reviewer_secondary"), str):
        migrated["reviewer_secondary"] = {
            "provider": DEFAULT_PROVIDER,
            "model": models["reviewer_secondary"],
        }
    if migrated:
        payload = {**payload, "roles": migrated}
    return payload


def load_global(path: Path | None = None) -> GlobalConfig:
    config_path = path or dungeory_home() / "global" / "global.toml"
    if not config_path.is_file():
        return GlobalConfig()
    try:
        payload = _fill_global_role_permissions(
            _migrate_legacy_models(_read_toml(config_path))
        )
        return GlobalConfig.model_validate(payload)
    except ValueError as exc:
        raise ConfigError(f"invalid global configuration: {exc}") from exc


def load_project(path: Path) -> ProjectConfig:
    try:
        payload = _migrate_legacy_models(_read_toml(path))
        return ProjectConfig.model_validate(payload)
    except ValueError as exc:
        raise ConfigError(f"invalid project configuration: {exc}") from exc


def merge_roles(global_roles: RolesConfig, project_roles: RolesConfig) -> RolesConfig:
    data: dict[str, Any] = {}
    project_set = project_roles.model_fields_set
    for name in type(global_roles).model_fields:
        base = getattr(global_roles, name).model_dump()
        if name in project_set:
            override = getattr(project_roles, name)
            base.update(override.model_dump(exclude_unset=True))
        data[name] = RoleModel.model_validate(base)
    return RolesConfig.model_validate(data)


def resolve_settings(global_config: GlobalConfig, project: ProjectConfig) -> ResolvedSettings:
    limit_data = {
        **global_config.limits.model_dump(),
        **project.limits.model_dump(exclude_unset=True),
    }
    return ResolvedSettings(
        roles=merge_roles(global_config.roles, project.roles),
        limits=Limits.model_validate(limit_data),
    )


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    if isinstance(value, list):
        items = ", ".join(_toml_value(item) for item in value)
        return f"[{items}]"
    if isinstance(value, dict):
        items = ", ".join(f"{key} = {_toml_value(item)}" for key, item in value.items())
        return f"{{ {items} }}"
    raise TypeError(f"unsupported TOML value: {type(value).__name__}")


def _dump_roles(roles: RolesConfig) -> list[str]:
    lines: list[str] = []
    for name in type(roles).model_fields:
        role = getattr(roles, name)
        lines.extend(
            [
                "",
                f"[roles.{name}]",
                f"provider = {_toml_value(role.provider)}",
                f"model = {_toml_value(role.model)}",
                f"backend = {_toml_value(role.backend)}",
                f"context = {_toml_value(role.context)}",
                f"permissions = {_toml_value(role.permissions)}",
            ]
        )
        if role.max_turns is not None:
            lines.append(f"max_turns = {_toml_value(role.max_turns)}")
        if role.run_budget_s is not None:
            lines.append(f"run_budget_s = {_toml_value(role.run_budget_s)}")
        if role.timeout_s is not None:
            lines.append(f"timeout_s = {_toml_value(role.timeout_s)}")
        if role.fallbacks:
            lines.append(
                "fallbacks = ["
                + ", ".join(
                    _toml_value(fallback.model_dump()) for fallback in role.fallbacks
                )
                + "]"
            )
    return lines


def dump_toml(payload: dict[str, Any]) -> str:
    lines: list[str] = []

    def write_table(table: dict[str, Any], prefix: str) -> None:
        scalars = [
            (key, value)
            for key, value in table.items()
            if not isinstance(value, dict)
        ]
        subtables = [
            (key, value)
            for key, value in table.items()
            if isinstance(value, dict)
        ]
        for key, value in scalars:
            lines.append(f"{key} = {_toml_value(value)}")
        for key, value in subtables:
            lines.append("")
            lines.append(f"[{prefix}{key}]")
            write_table(value, f"{prefix}{key}.")

    write_table(payload, "")
    return "\n".join(lines) + "\n"


def dump_global(config: GlobalConfig) -> str:
    lines = _dump_roles(config.roles)
    lines.extend(["", "[limits]"])
    for key, value in config.limits.model_dump().items():
        lines.append(f"{key} = {_toml_value(value)}")
    return "\n".join(lines) + "\n"


def dump_project(project: ProjectConfig, *, include_defaults: bool = True) -> str:
    lines = [
        f"slug = {_toml_value(project.slug)}",
        f"repo = {_toml_value(str(project.repo))}",
        f"base_branch = {_toml_value(project.base_branch)}",
        f"brain_dir = {_toml_value(project.brain_dir)}",
        f"approval = {_toml_value(project.approval)}",
    ]
    if project.github is not None:
        lines.append(f"github = {_toml_value(project.github)}")

    lines.extend(["", "[commands]"])
    for key, value in project.commands.model_dump().items():
        lines.append(f"{key} = {_toml_value(value)}")

    if include_defaults:
        lines.extend(_dump_roles(project.roles))
        lines.extend(["", "[limits]"])
        for key, value in project.limits.model_dump().items():
            lines.append(f"{key} = {_toml_value(value)}")

    lines.extend(["", "[telegram]"])
    lines.append(f"chat_id = {_toml_value(project.telegram.chat_id or '')}")
    lines.append(f"topic_id = {_toml_value(project.telegram.topic_id or 0)}")
    return "\n".join(lines) + "\n"
