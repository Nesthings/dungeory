from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from dungeory.config import (
    GlobalConfig,
    Limits,
    ModelTarget,
    ProjectConfig,
    RoleModel,
    RolesConfig,
    dump_global,
    dump_project,
    load_global,
    load_project,
    resolve_settings,
)
from dungeory.errors import ConfigError


def test_missing_global_uses_defaults(tmp_path: Path) -> None:
    config = load_global(tmp_path / "missing.toml")
    assert config.roles.builder.provider == "opencode-go"
    assert config.roles.builder.model == "deepseek-v4-pro"
    assert config.roles.builder.backend == "hermes"
    assert config.roles.builder.permissions == [
        "read",
        "edit",
        "bash",
        "glob",
        "grep",
    ]
    assert config.roles.gatekeeper.permissions == []
    assert config.roles.for_role("spec-writer").model == "kimi-k3.1-pro"
    assert config.roles.for_role("unknown").model == "deepseek-v4.1-flash"
    assert config.limits.max_iterations == 3


def test_global_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "global.toml"
    path.write_text(dump_global(GlobalConfig()), encoding="utf-8")
    config = load_global(path)
    assert config.roles.code.provider == "opencode-go"
    assert config.roles.code.model == "glm-5.3"
    assert config.limits.run_timeout_s == 900


def test_project_roundtrip_and_overrides(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    project = ProjectConfig(
        slug="demo",
        repo=repo,
        github="acme/demo",
        limits=Limits(max_iterations=2),
        roles=RolesConfig(
            builder=RoleModel(
                provider="anthropic",
                model="claude-sonnet-4.6",
                fallbacks=[
                    ModelTarget(
                        provider="openrouter",
                        model="anthropic/claude-sonnet-4.6",
                    )
                ],
                backend="opencode",
                context="role-session",
                permissions=["read", "edit", "bash"],
                max_turns=12,
            )
        ),
    )
    path = tmp_path / "project.toml"
    path.write_text(dump_project(project), encoding="utf-8")
    loaded = load_project(path)
    assert loaded.slug == "demo"
    assert loaded.repo == repo
    assert loaded.github == "acme/demo"
    resolved = resolve_settings(GlobalConfig(), loaded)
    assert resolved.limits.max_iterations == 2
    assert resolved.roles.builder.provider == "anthropic"
    assert resolved.roles.builder.model == "claude-sonnet-4.6"
    assert resolved.roles.builder.backend == "opencode"
    assert resolved.roles.builder.context == "role-session"
    assert resolved.roles.builder.permissions == ["read", "edit", "bash"]
    assert resolved.roles.builder.max_turns == 12
    assert resolved.roles.builder.fallbacks[0].provider == "openrouter"
    assert resolved.roles.spec_writer.model == "kimi-k3.1-pro"


def test_project_without_sections_inherits_global(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    path = tmp_path / "project.toml"
    path.write_text(f'slug = "demo"\nrepo = "{repo}"\n', encoding="utf-8")
    loaded = load_project(path)
    resolved = resolve_settings(GlobalConfig(), loaded)
    assert resolved.roles.builder.model == "deepseek-v4-pro"
    assert resolved.roles.builder.provider == "opencode-go"
    assert resolved.limits.max_iterations == 3


def test_project_role_override_keeps_global_provider(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    path = tmp_path / "project.toml"
    path.write_text(
        f'slug = "demo"\nrepo = "{repo}"\n\n[roles.builder]\nmodel = "custom-model"\n',
        encoding="utf-8",
    )
    loaded = load_project(path)
    resolved = resolve_settings(GlobalConfig(), loaded)
    assert resolved.roles.builder.provider == "opencode-go"
    assert resolved.roles.builder.model == "custom-model"


def test_global_role_inherits_default_permissions(tmp_path: Path) -> None:
    path = tmp_path / "global.toml"
    path.write_text(
        '[roles.builder]\nprovider = "opencode-go"\nmodel = "custom"\n',
        encoding="utf-8",
    )
    config = load_global(path)
    assert config.roles.builder.permissions == [
        "read",
        "edit",
        "bash",
        "glob",
        "grep",
    ]


def test_legacy_models_are_migrated(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    path = tmp_path / "project.toml"
    path.write_text(
        f'''slug = "demo"
repo = "{repo}"

[models]
builder = "legacy-builder"
reviewer = "legacy-reviewer"
''',
        encoding="utf-8",
    )
    loaded = load_project(path)
    resolved = resolve_settings(GlobalConfig(), loaded)
    assert resolved.roles.builder.provider == "opencode-go"
    assert resolved.roles.builder.model == "legacy-builder"
    assert resolved.roles.code.model == "legacy-reviewer"


@pytest.mark.parametrize("slug", ["Demo", "-demo", "demo space", "demo/../x", ""])
def test_invalid_slug(tmp_path: Path, slug: str) -> None:
    with pytest.raises(ValidationError):
        ProjectConfig(slug=slug, repo=tmp_path)


def test_invalid_toml(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text("not = [", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_project(path)


def test_unknown_keys_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    path = tmp_path / "project.toml"
    path.write_text(f'slug = "demo"\nrepo = "{repo}"\nextra = true\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_project(path)


def test_role_targets_include_fallbacks() -> None:
    role = RoleModel(
        provider="openai",
        model="gpt-5.4",
        fallbacks=[ModelTarget(provider="openrouter", model="openai/gpt-5.4")],
    )
    assert [target.provider for target in role.targets()] == ["openai", "openrouter"]
