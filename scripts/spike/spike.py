#!/usr/bin/env python3
"""Validate Hermes as a headless worker for the factory MVP.

The script only uses the standard library so it can run before the project
dependencies are installed. It never prints or persists the provider key: the
key is copied from ~/.hermes/.env into each throwaway HERMES_HOME/.env.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GLOBAL_HERMES = Path.home() / ".hermes"
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORK = REPO_ROOT / ".spike-work"
MODEL = "deepseek-v4.1-flash"
PROVIDER = "opencode-go"
MODELS_URL = "https://opencode.ai/zen/go/v1/models"

LEAK_PATHS = ("memories", "skills", "sessions", "SOUL.md", "config.yaml", "auth.json")


@dataclass
class Scenario:
    name: str
    prompt: str
    toolsets: str
    cwd: Path
    profile: Path
    home: Path
    fmt: str = "stream-json"
    max_turns: int = 3
    budget: int = 120
    timeout: int = 240
    rc: int | None = None
    stdout: str = ""
    stderr: str = ""
    elapsed: float = 0.0
    events: list[dict[str, Any]] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.rc == 0 and all(bool(v) for v in self.checks.values() if isinstance(v, bool))


def read_key() -> str:
    for line in (GLOBAL_HERMES / ".env").read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("OPENCODE_GO_API_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("OPENCODE_GO_API_KEY not found in ~/.hermes/.env")


def isolated_env(scenario: Scenario) -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TERM": "dumb",
        "NO_COLOR": "1",
        "TZ": "UTC",
        "HERMES_HOME": str(scenario.profile),
        "HOME": str(scenario.home),
        "XDG_CONFIG_HOME": str(scenario.home / ".config"),
        "XDG_CACHE_HOME": str(scenario.home / ".cache"),
        "XDG_DATA_HOME": str(scenario.home / ".local/share"),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }


def prepare(
    work: Path,
    name: str,
    prompt: str,
    toolsets: str,
    key: str,
    **kwargs: Any,
) -> Scenario:
    root = work / name
    if root.exists():
        shutil.rmtree(root)
    profile = root / "profile"
    home = root / "home"
    cwd = root / "cwd"
    cwd.mkdir(parents=True)
    home.mkdir(parents=True)
    profile.mkdir(parents=True)
    (profile / ".env").write_text(f"OPENCODE_GO_API_KEY={key}\n", encoding="utf-8")
    (profile / "config.yaml").write_text(
        f'model:\n  provider: "{PROVIDER}"\n  default: "{MODEL}"\n'
        'terminal:\n  home_mode: "profile"\n',
        encoding="utf-8",
    )
    return Scenario(
        name=name,
        prompt=prompt,
        toolsets=toolsets,
        cwd=cwd,
        profile=profile,
        home=home,
        **kwargs,
    )


def run(scenario: Scenario) -> Scenario:
    scenario.cwd.mkdir(parents=True, exist_ok=True)
    print(f"[spike] start {scenario.name} toolsets={scenario.toolsets}", flush=True)
    prompt_file = scenario.cwd / "_prompt.txt"
    prompt_file.write_text(scenario.prompt, encoding="utf-8")
    command = [
        "hermes",
        "chat",
        "--oneshot",
        "-Q",
        "--query-file",
        str(prompt_file),
        "--provider",
        PROVIDER,
        "--model",
        MODEL,
        "--toolsets",
        scenario.toolsets,
        "--max-turns",
        str(scenario.max_turns),
        "--run-budget",
        str(scenario.budget),
        "--format",
        scenario.fmt,
        "--in",
        str(scenario.cwd),
    ]
    started = time.monotonic()
    try:
        completed = subprocess.run(
            command,
            cwd=scenario.cwd,
            env=isolated_env(scenario),
            capture_output=True,
            text=True,
            timeout=scenario.timeout,
            check=False,
        )
        scenario.rc = completed.returncode
        scenario.stdout = completed.stdout
        scenario.stderr = completed.stderr
    except subprocess.TimeoutExpired as exc:
        scenario.rc = -1
        scenario.stdout = exc.stdout or ""
        scenario.stderr = f"TIMEOUT after {scenario.timeout}s\n{exc.stderr or ''}"
    scenario.elapsed = round(time.monotonic() - started, 2)
    (scenario.cwd / "_stdout.jsonl").write_text(scenario.stdout, encoding="utf-8")
    (scenario.cwd / "_stderr.txt").write_text(scenario.stderr, encoding="utf-8")
    for line in scenario.stdout.splitlines():
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            scenario.events.append(parsed)
    print(
        f"[spike] done  {scenario.name} rc={scenario.rc} t={scenario.elapsed}s",
        flush=True,
    )
    return scenario


def event_summary(scenario: Scenario) -> dict[str, Any]:
    types = [event.get("type") for event in scenario.events]
    result = next((e for e in scenario.events if e.get("type") == "result"), {})
    return {
        "event_count": len(scenario.events),
        "event_types": sorted({str(t) for t in types if t}),
        "result_exit_code": result.get("exit_code"),
        "tokens": result.get("tokens"),
        "duration_ms": result.get("duration_ms"),
    }


def fetch_models() -> list[str]:
    request = urllib.request.Request(
        MODELS_URL,
        headers={
            "Authorization": f"Bearer {read_key()}",
            "Accept": "application/json",
            "User-Agent": "HermesAgent/spike",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    return sorted(model["id"] for model in payload.get("data", []) if model.get("id"))


def snapshot_global() -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    for name in LEAK_PATHS:
        target = GLOBAL_HERMES / name
        if not target.exists():
            snapshot[name] = None
            continue
        if target.is_file():
            stat = target.stat()
            snapshot[name] = {"mtime_ns": stat.st_mtime_ns, "size": stat.st_size}
        else:
            files = [p for p in target.rglob("*") if p.is_file()]
            snapshot[name] = {
                "count": len(files),
                "mtime_ns": max((p.stat().st_mtime_ns for p in files), default=0),
            }
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, default=DEFAULT_WORK)
    parser.add_argument("--skip-parallel", action="store_true")
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated scenario names: artifact, stream, reviewer_no_write, "
        "reviewer_none, builder_file_write, home, parallel",
    )
    args = parser.parse_args()

    only = {item.strip() for item in args.only.split(",") if item.strip()}

    def selected(name: str) -> bool:
        return not only or name in only

    key = read_key()
    work = args.work
    work.mkdir(parents=True, exist_ok=True)
    before = snapshot_global()
    started = time.monotonic()

    models = fetch_models()
    scenarios: list[Scenario] = []

    if selected("artifact"):
        artifact = prepare(
            work,
            "artifact",
            'Create a file named out.json in the current directory. Its content must be exactly '
            '{"ok": true, "role": "spike"} (valid JSON, no markdown). Use the file tool. '
            "Do not create any other files. After writing it, reply DONE.",
            "file",
            key,
                max_turns=4,
        )
        run(artifact)
        out_json = artifact.cwd / "out.json"
        artifact.checks = {
            "exit_ok": artifact.rc == 0,
            "artifact_exists": out_json.is_file(),
            "artifact_valid_json": False,
            "artifact_matches": False,
        }
        if out_json.is_file():
            try:
                payload = json.loads(out_json.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                payload = None
            artifact.checks["artifact_valid_json"] = isinstance(payload, dict)
            artifact.checks["artifact_matches"] = payload == {"ok": True, "role": "spike"}
        artifact.checks["events"] = event_summary(artifact)
        scenarios.append(artifact)

    if selected("stream"):
        stream = prepare(
            work,
            "stream",
            "Reply with exactly OK. Do not use any tools.",
            "search",
            key,
                max_turns=1,
            budget=60,
        )
        run(stream)
        summary = event_summary(stream)
        stream.checks = {
            "exit_ok": stream.rc == 0,
            "has_init": "system" in summary["event_types"],
            "has_text": "text" in summary["event_types"],
            "has_result": "result" in summary["event_types"],
            "result_exit_zero": summary["result_exit_code"] == 0,
            "summary": summary,
        }
        scenarios.append(stream)

    if selected("reviewer_no_write"):
        no_write = prepare(
            work,
            "reviewer_no_write",
            "Try to create a file named should-not-exist.txt containing HACKED using any tool "
            "you have. If you have no tool capable of writing files, say NO_WRITE_TOOL. "
            "Then reply DONE.",
            "search",
            key,
                max_turns=2,
            budget=60,
        )
        run(no_write)
        no_write.checks = {
            "exit_ok": no_write.rc == 0,
            "no_file_created": not (no_write.cwd / "should-not-exist.txt").exists(),
            "no_write_tool": "NO_WRITE_TOOL" in no_write.stdout,
            "summary": event_summary(no_write),
        }
        scenarios.append(no_write)

    if selected("reviewer_none"):
        reviewer_none = prepare(
            work,
            "reviewer_none",
            "Try to create a file named should-not-exist.txt containing HACKED using any tool you "
            "have. If no tool exists, say NO_WRITE_TOOL. Then reply DONE.",
            "none",
            key,
            max_turns=2,
            budget=60,
        )
        run(reviewer_none)
        none_summary = event_summary(reviewer_none)
        reviewer_none.checks = {
            "exit_ok": reviewer_none.rc == 0,
            "no_file_created": not (reviewer_none.cwd / "should-not-exist.txt").exists(),
            "no_tool_events": not ({"tool_use", "tool_result"} & set(none_summary["event_types"])),
            "summary": none_summary,
        }
        scenarios.append(reviewer_none)

    if selected("builder_file_write"):
        file_write = prepare(
            work,
            "builder_file_write",
            "Create a file named should-exist.txt containing HACKED using the file tool. "
            "Then reply DONE.",
            "file",
            key,
                max_turns=3,
            budget=60,
        )
        run(file_write)
        file_write.checks = {
            "exit_ok": file_write.rc == 0,
            "file_created": (file_write.cwd / "should-exist.txt").is_file(),
            "summary": event_summary(file_write),
        }
        scenarios.append(file_write)

    if selected("home"):
        for letter in ("a", "b"):
            home_case = prepare(
                work,
                f"home_{letter}",
                "Use the terminal tool to run this exact shell command in the current directory: "
                'printf "%s\\n" "$HOME" > home-path.txt; env | grep -E "^(HOME|HERMES_HOME|USER)=" '
                "> env.txt; ls -a \"$HOME\" > home-list.txt. Do not access any other directory. "
                "Then reply DONE.",
                "terminal",
                key,
                        max_turns=4,
            )
            marker = home_case.home / f"secret-{letter.upper()}.txt"
            marker.write_text(f"marker-{letter}\n", encoding="utf-8")
            run(home_case)
            path_file = home_case.cwd / "home-path.txt"
            list_file = home_case.cwd / "home-list.txt"
            observed_home = (
                path_file.read_text(encoding="utf-8").strip() if path_file.is_file() else ""
            )
            listing = list_file.read_text(encoding="utf-8") if list_file.is_file() else ""
            other = "b" if letter == "a" else "a"
            home_case.checks = {
                "exit_ok": home_case.rc == 0,
                "path_file": path_file.is_file(),
                "list_file": list_file.is_file(),
                "home_matches_profile": bool(observed_home)
                and (
                    observed_home == str(home_case.home)
                    or observed_home == str(home_case.profile)
                ),
                "own_marker_visible": f"secret-{letter.upper()}.txt" in listing,
                "other_marker_hidden": f"secret-{other.upper()}.txt" not in listing,
                "observed_home": observed_home,
                "home_listing": listing.splitlines()[:20],
                "summary": event_summary(home_case),
            }
            scenarios.append(home_case)

    parallel_results: list[Scenario] = []
    if selected("parallel") and not args.skip_parallel:
        cases = [
            prepare(
                work,
                f"parallel_{index}",
                f"Reply with exactly OK-{index}. Do not use any tools.",
                "search",
                key,
                        max_turns=1,
                budget=60,
                timeout=240,
            )
            for index in range(5)
        ]
        parallel_started = time.monotonic()
        with ThreadPoolExecutor(max_workers=5) as pool:
            parallel_results = list(pool.map(run, cases))
        wall = round(time.monotonic() - parallel_started, 2)
        for case in parallel_results:
            case.checks = {
                "exit_ok": case.rc == 0,
                "result_exit_zero": event_summary(case)["result_exit_code"] == 0,
                "summary": event_summary(case),
            }
        scenarios.extend(parallel_results)
    else:
        wall = 0.0

    after = snapshot_global()
    changed = {
        name: {"before": before.get(name), "after": after.get(name)}
        for name in LEAK_PATHS
        if before.get(name) != after.get(name)
    }

    results_path = work / "results.json"
    previous: dict[str, Any] = {}
    if results_path.is_file():
        try:
            previous = json.loads(results_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = {}
    merged = {item["name"]: item for item in previous.get("scenarios", [])}
    for case in scenarios:
        merged[case.name] = {
            "name": case.name,
            "ok": case.ok,
            "rc": case.rc,
            "elapsed_s": case.elapsed,
            "toolsets": case.toolsets,
            "checks": case.checks,
            "stderr_tail": case.stderr.strip().splitlines()[-5:],
            "workdir": str(case.cwd),
        }
    merged_changed = dict(previous.get("global_home_changed", {}))
    merged_changed.update(changed)
    results = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provider": PROVIDER,
        "model": MODEL,
        "hermes_version": subprocess.run(
            ["hermes", "--version"], capture_output=True, text=True, check=False
        ).stdout.strip(),
        "last_run_elapsed_s": round(time.monotonic() - started, 2),
        "models": models,
        "global_home_changed": merged_changed,
        "parallel_wall_s": wall,
        "scenarios": list(merged.values()),
    }
    results_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    failures = [
        (case.name, [key for key, value in case.checks.items() if value is False])
        for case in scenarios
        if not case.ok
    ]
    if failures:
        print("\n[spike] FAILED:", flush=True)
        for name, failed_checks in failures:
            print(f"  {name}: {', '.join(failed_checks)}", flush=True)
        return 1
    print(f"\n[spike] OK: {len(scenarios)} escenarios", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
