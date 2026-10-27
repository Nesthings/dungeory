from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from dungeory.config import dungeory_home as default_dungeory_home
from dungeory.fs import write_atomic

PROVIDER_ENV: dict[str, tuple[str, ...]] = {
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "google": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "openrouter": ("OPENROUTER_API_KEY",),
    "opencode-go": ("OPENCODE_GO_API_KEY",),
    "opencode-zen": ("OPENCODE_ZEN_API_KEY",),
    "zai": ("GLM_API_KEY", "ZAI_API_KEY"),
    "kimi-coding": ("KIMI_API_KEY", "MOONSHOT_API_KEY"),
    "minimax": ("MINIMAX_API_KEY",),
    "minimax-cn": ("MINIMAX_CN_API_KEY",),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "xai": ("XAI_API_KEY",),
    "groq": ("GROQ_API_KEY",),
    "mistral": ("MISTRAL_API_KEY",),
    "nous": (),
    "ollama": (),
    "lmstudio": (),
    "local": (),
    "deterministic": (),
}


def normalize_provider(provider: str) -> str:
    return provider.strip().lower()


def env_names_for(provider: str) -> tuple[str, ...]:
    return PROVIDER_ENV.get(normalize_provider(provider), ())


def provider_is_keyless(provider: str) -> bool:
    return normalize_provider(provider) in {
        "nous",
        "ollama",
        "lmstudio",
        "local",
        "deterministic",
    }


def _parse_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, value = line.partition("=")
        key = key.strip()
        if not key:
            continue
        values[key] = value.strip().strip("\"'")
    return values


def _sources(dungeory_home: Path | None) -> list[dict[str, str]]:
    home = dungeory_home or default_dungeory_home()
    sources: list[dict[str, str]] = [dict(os.environ)]
    sources.append(_parse_env_file(home / ".env"))
    hermes_home = Path.home() / ".hermes"
    sources.append(_parse_env_file(hermes_home / ".env"))
    return sources


def load_provider_env(
    providers: Iterable[str],
    dungeory_home: Path | None = None,
) -> dict[str, str]:
    names: list[str] = []
    for provider in providers:
        for name in env_names_for(provider):
            if name not in names:
                names.append(name)
    if not names:
        return {}
    sources = _sources(dungeory_home)
    resolved: dict[str, str] = {}
    for name in names:
        for source in sources:
            value = source.get(name, "").strip()
            if value:
                resolved[name] = value
                break
    return resolved


def missing_provider_keys(
    providers: Iterable[str],
    dungeory_home: Path | None = None,
) -> dict[str, tuple[str, ...]]:
    unique = {normalize_provider(provider) for provider in providers}
    env = load_provider_env(unique, dungeory_home)
    missing: dict[str, tuple[str, ...]] = {}
    for provider in sorted(unique):
        if provider_is_keyless(provider):
            continue
        names = env_names_for(provider)
        if not names:
            missing[provider] = ("(sin mapeo de credencial)",)
            continue
        if not any(name in env for name in names):
            missing[provider] = names
    return missing


def provider_connected(provider: str, dungeory_home: Path | None = None) -> bool:
    if provider_is_keyless(provider):
        return True
    return normalize_provider(provider) not in missing_provider_keys(
        [provider], dungeory_home
    )


def write_profile_env(profile: Path, env: dict[str, str]) -> None:
    lines = [f"{name}={value}" for name, value in sorted(env.items())]
    write_atomic(profile / ".env", "\n".join(lines) + ("\n" if lines else ""))
