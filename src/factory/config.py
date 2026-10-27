from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from factory.errors import ConfigError

DEFAULT_GLOBAL: dict[str, Any] = {
    "models": {
        "default": "deepseek-v4.1-flash",
        "spec_writer": "kimi-k3.1-pro",
        "builder": "deepseek-v4-pro",
        "reviewer": "glm-5.3",
        "reviewer_secondary": "grok-4.7",
    },
    "limits": {
        "max_iterations": 3,
        "run_timeout_s": 900,
        "max_turns": 40,
        "run_budget_s": 600,
    },
}


def factory_home() -> Path:
    raw = os.environ.get("FACTORY_HOME")
    return Path(raw).expanduser().resolve() if raw else Path.home() / ".factory"


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_iterations: int = Field(default=3, ge=1, le=10)
    run_timeout_s: int = Field(default=900, ge=30)
    max_turns: int = Field(default=40, ge=1)
    run_budget_s: int = Field(default=600, ge=30)


class ModelConfig(BaseModel):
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

    models: ModelConfig = Field(default_factory=ModelConfig)
    limits: Limits = Field(default_factory=Limits)


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str
    repo: Path
    base_branch: str = "main"
    github: str | None = None
    brain_dir: str = "brain"
    approval: Literal["pr", "direct"] = "pr"
    commands: Commands = Field(default_factory=Commands)
    models: ModelConfig = Field(default_factory=ModelConfig)
    limits: Limits = Field(default_factory=Limits)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)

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
    models: ModelConfig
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


def load_global(path: Path | None = None) -> GlobalConfig:
    config_path = path or factory_home() / "global" / "global.toml"
    if not config_path.is_file():
        return GlobalConfig.model_validate(DEFAULT_GLOBAL)
    try:
        return GlobalConfig.model_validate(_read_toml(config_path))
    except ValueError as exc:
        raise ConfigError(f"invalid global configuration: {exc}") from exc


def load_project(path: Path) -> ProjectConfig:
    try:
        return ProjectConfig.model_validate(_read_toml(path))
    except ValueError as exc:
        raise ConfigError(f"invalid project configuration: {exc}") from exc


def resolve_settings(global_config: GlobalConfig, project: ProjectConfig) -> ResolvedSettings:
    model_data = {
        **global_config.models.model_dump(),
        **project.models.model_dump(exclude_unset=True),
    }
    limit_data = {
        **global_config.limits.model_dump(),
        **project.limits.model_dump(exclude_unset=True),
    }
    return ResolvedSettings(
        models=ModelConfig.model_validate(model_data),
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
    raise TypeError(f"unsupported TOML value: {type(value).__name__}")


def dump_global(config: GlobalConfig) -> str:
    lines = ["[models]"]
    for key, value in config.models.model_dump().items():
        lines.append(f"{key} = {_toml_value(value)}")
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
        lines.extend(["", "[models]"])
        for key, value in project.models.model_dump().items():
            lines.append(f"{key} = {_toml_value(value)}")

        lines.extend(["", "[limits]"])
        for key, value in project.limits.model_dump().items():
            lines.append(f"{key} = {_toml_value(value)}")

    lines.extend(["", "[telegram]"])
    lines.append(f"chat_id = {_toml_value(project.telegram.chat_id or '')}")
    lines.append(f"topic_id = {_toml_value(project.telegram.topic_id or 0)}")
    return "\n".join(lines) + "\n"
