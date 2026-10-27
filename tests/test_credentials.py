from __future__ import annotations

from pathlib import Path

import pytest

from dungeory.credentials import (
    env_names_for,
    load_provider_env,
    missing_provider_keys,
    provider_connected,
    write_profile_env,
)


def test_load_from_dungeory_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    (tmp_path / ".env").write_text(
        "ANTHROPIC_API_KEY=anthropic-key\nOPENAI_API_KEY=openai-key\n",
        encoding="utf-8",
    )
    env = load_provider_env(["anthropic", "openai"], tmp_path)
    assert env["ANTHROPIC_API_KEY"] == "anthropic-key"
    assert env["OPENAI_API_KEY"] == "openai-key"


def test_process_env_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "from-process")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    (tmp_path / ".env").write_text("GEMINI_API_KEY=from-file\n", encoding="utf-8")
    env = load_provider_env(["google"], tmp_path)
    assert env["GEMINI_API_KEY"] == "from-process"


def test_missing_keys_and_keyless(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    missing = missing_provider_keys(
        ["anthropic", "deterministic", "unknown-provider"], tmp_path
    )
    assert "anthropic" in missing
    assert "deterministic" not in missing
    assert "unknown-provider" in missing
    assert provider_connected("deterministic", tmp_path)
    assert not provider_connected("anthropic", tmp_path)
    assert not provider_connected("unknown-provider", tmp_path)


def test_write_profile_env_is_private(tmp_path: Path) -> None:
    profile = tmp_path / "profile"
    profile.mkdir()
    write_profile_env(profile, {"OPENAI_API_KEY": "x", "ANTHROPIC_API_KEY": "y"})
    text = (profile / ".env").read_text(encoding="utf-8")
    assert "OPENAI_API_KEY=x" in text
    assert "ANTHROPIC_API_KEY=y" in text
    assert (profile / ".env").stat().st_mode & 0o777 == 0o600


def test_unknown_provider_has_no_known_env() -> None:
    assert env_names_for("unknown") == ()
