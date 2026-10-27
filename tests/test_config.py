from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from factory.config import (
    GlobalConfig,
    Limits,
    ModelConfig,
    ProjectConfig,
    dump_global,
    dump_project,
    load_global,
    load_project,
    resolve_settings,
)
from factory.errors import ConfigError


def test_missing_global_uses_defaults(tmp_path: Path) -> None:
    config = load_global(tmp_path / "missing.toml")
    assert config.models.builder == "deepseek-v4-pro"
    assert config.models.for_role("spec-writer") == "kimi-k3.1-pro"
    assert config.models.for_role("unknown") == config.models.default
    assert config.limits.max_iterations == 3


def test_global_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "global.toml"
    path.write_text(dump_global(GlobalConfig()), encoding="utf-8")
    config = load_global(path)
    assert config.models.reviewer == "glm-5.3"
    assert config.limits.run_timeout_s == 900


def test_project_roundtrip_and_overrides(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    project = ProjectConfig(
        slug="demo",
        repo=repo,
        github="acme/demo",
        limits=Limits(max_iterations=2),
        models=ModelConfig(builder="deepseek-v4.1-flash"),
    )
    path = tmp_path / "project.toml"
    path.write_text(dump_project(project), encoding="utf-8")
    loaded = load_project(path)
    assert loaded.slug == "demo"
    assert loaded.repo == repo
    assert loaded.github == "acme/demo"
    resolved = resolve_settings(GlobalConfig(), loaded)
    assert resolved.limits.max_iterations == 2
    assert resolved.models.builder == "deepseek-v4.1-flash"
    assert resolved.models.spec_writer == "kimi-k3.1-pro"


def test_project_without_sections_inherits_global(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    path = tmp_path / "project.toml"
    path.write_text(f'slug = "demo"\nrepo = "{repo}"\n', encoding="utf-8")
    loaded = load_project(path)
    resolved = resolve_settings(GlobalConfig(), loaded)
    assert resolved.models.builder == "deepseek-v4-pro"
    assert resolved.limits.max_iterations == 3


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
