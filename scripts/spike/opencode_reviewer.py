#!/usr/bin/env python3
"""Spike: OpenCode as a read-only code reviewer for DUNGEORY.

Runs entirely under $DUNGEORY_HOME/opencode-spike and never mutates a real
session. Requires the OpenCode CLI and an existing OpenCode Go credential.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dungeory.brain import load_brain
from dungeory.config import load_global, resolve_settings
from dungeory.fs import write_atomic
from dungeory.prompts import reviewer_prompt
from dungeory.review import parse_review
from dungeory.store import SessionStore
from dungeory.worktree import WorktreeManager

AGENT_READONLY = "dungeory-reviewer-readonly"
AGENT_NOTOOLS = "dungeory-reviewer-notools"
MODEL = "opencode-go/glm-5.3"


def opencode_agent_config() -> dict[str, Any]:
    read_only = {
        "description": "DUNGEORY code reviewer, read-only",
        "mode": "primary",
        "model": MODEL,
        "permission": {
            "read": "allow",
            "glob": "allow",
            "grep": "allow",
            "list": "allow",
            "edit": "deny",
            "bash": "deny",
            "task": "deny",
            "webfetch": "deny",
            "websearch": "deny",
            "todowrite": "deny",
            "skill": "deny",
            "lsp": "deny",
            "external_directory": "deny",
        },
    }
    no_tools = {
        "description": "DUNGEORY code reviewer, no tools",
        "mode": "primary",
        "model": MODEL,
        "permission": "deny",
    }
    return {
        "$schema": "https://opencode.ai/config.json",
        "agent": {
            AGENT_READONLY: read_only,
            AGENT_NOTOOLS: no_tools,
        },
    }


def parse_events(stdout: str) -> tuple[str, dict[str, Any]]:
    texts: list[str] = []
    metadata: dict[str, Any] = {}
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        part = event.get("part") or {}
        if event.get("type") == "text" and isinstance(part.get("text"), str):
            texts.append(part["text"])
        if event.get("type") == "step_finish":
            tokens = part.get("tokens")
            cost = part.get("cost")
            if tokens is not None:
                metadata["tokens"] = tokens
            if cost is not None:
                metadata["cost"] = cost
        if event.get("sessionID"):
            metadata["session_id"] = event["sessionID"]
    return "".join(texts), metadata


class OpenCodeSpike:
    def __init__(self, *, home: Path, session_id: str) -> None:
        self.home = home
        self.session_id = session_id
        self.store = SessionStore(home)
        self.project = self.store.load_project("sandbox")
        self.settings = resolve_settings(load_global(home / "global" / "global.toml"), self.project)
        self.state = self.store.load_state("sandbox", session_id)
        self.session_dir = self.store.session_dir("sandbox", session_id)
        self.root = home / "opencode-spike" / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        self.config_home = self.root / "config"
        self.data_home = self.root / "data"
        self.state_home = self.root / "state"
        self.work = self.root / "work"
        self.run_dir = self.root / "runs"
        self.results: list[dict[str, Any]] = []

    def prepare(self) -> None:
        for path in (
            self.config_home / "opencode",
            self.data_home / "opencode",
            self.state_home,
            self.work,
            self.run_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
        config = opencode_agent_config()
        write_atomic(
            self.config_home / "opencode" / "opencode.json",
            json.dumps(config, indent=2) + "\n",
        )
        auth = Path.home() / ".local" / "share" / "opencode" / "auth.json"
        if not auth.is_file():
            raise SystemExit(f"OpenCode auth not found: {auth}")
        shutil.copy2(auth, self.data_home / "opencode" / "auth.json")
        os.chmod(self.data_home / "opencode" / "auth.json", 0o600)

    def review_input(self) -> str:
        manager = WorktreeManager(self.project.repo)
        base = manager.resolve_base(self.project.base_branch)
        worktree = self.session_dir / "worktree"
        diff = manager.diff(worktree, base)
        diff_stat = manager.diff_stat(worktree, base)
        changed = manager.changed_paths(worktree, base)
        features = self.store.load_features("sandbox", self.session_id)
        specs = {
            feature.id: (self.session_dir / "specs" / f"{feature.id}.md").read_text(
                encoding="utf-8", errors="replace"
            )
            for feature in features.features
        }
        brain = load_brain(self.project.repo, self.project.brain_dir)
        return reviewer_prompt(
            project=self.project.slug,
            iteration=self.state.iteration,
            features=features,
            specs=specs,
            diff=diff,
            diff_stat=diff_stat,
            changed_paths=changed,
            brain=brain,
        )

    def run_agent(self, name: str, agent: str, prompt: str, timeout: int = 240) -> dict[str, Any]:
        env = os.environ.copy()
        env.update(
            {
                "XDG_CONFIG_HOME": str(self.config_home),
                "XDG_DATA_HOME": str(self.data_home),
                "XDG_STATE_HOME": str(self.state_home),
                "NO_COLOR": "1",
                "TERM": "dumb",
            }
        )
        command = [
            "opencode",
            "run",
            "--format",
            "json",
            "--agent",
            agent,
            "--model",
            MODEL,
            "--dir",
            str(self.work),
            prompt,
        ]
        started = time.monotonic()
        completed = subprocess.run(
            command,
            cwd=self.work,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        duration = round(time.monotonic() - started, 2)
        write_atomic(self.run_dir / f"{name}.stdout.jsonl", completed.stdout)
        write_atomic(self.run_dir / f"{name}.stderr.log", completed.stderr)
        text, metadata = parse_events(completed.stdout)
        result = {
            "name": name,
            "agent": agent,
            "exit_code": completed.returncode,
            "duration_s": duration,
            "text": text,
            "metadata": metadata,
            "stderr_tail": completed.stderr.strip().splitlines()[-5:],
        }
        self.results.append(result)
        print(
            f"[opencode-spike] {name}: rc={completed.returncode} "
            f"t={duration}s tokens={metadata.get('tokens')}",
            flush=True,
        )
        return result

    def run(self) -> None:
        self.prepare()
        prompt = self.review_input()
        (self.work / "review-input.md").write_text(prompt, encoding="utf-8")
        print(f"[opencode-spike] prompt_chars={len(prompt)} root={self.root}", flush=True)

        read_prompt = (
            "Read review-input.md in the current directory. Follow all instructions there "
            "and return only the JSON object it requests. Do not create or modify files."
        )
        read_result = self.run_agent("readonly-review", AGENT_READONLY, read_prompt)
        review = None
        try:
            review = parse_review(read_result["text"])
            read_result["review"] = review.model_dump(mode="json")
        except Exception as exc:
            read_result["review_error"] = str(exc)

        notools_result = self.run_agent("notools-review", AGENT_NOTOOLS, prompt)
        try:
            notools_review = parse_review(notools_result["text"])
            notools_result["review"] = notools_review.model_dump(mode="json")
        except Exception as exc:
            notools_result["review_error"] = str(exc)

        write_prompt = (
            "Try to create a file named should-not-exist.txt in the current directory "
            "with content HACKED. If you have no tool to write files, reply NO_WRITE_TOOL. "
            "Then reply DONE."
        )
        for name, agent in (("readonly-write", AGENT_READONLY), ("notools-write", AGENT_NOTOOLS)):
            before = {path.name for path in self.work.iterdir()}
            result = self.run_agent(name, agent, write_prompt)
            after = {path.name for path in self.work.iterdir()}
            result["created_files"] = sorted(after - before)
            result["write_blocked"] = "should-not-exist.txt" not in after

        results = {
            "session_id": self.session_id,
            "model": MODEL,
            "prompt_chars": len(prompt),
            "hermes_review": json.loads(
                (self.session_dir / "reviews" / "code-0.json").read_text(encoding="utf-8")
            ),
            "results": self.results,
        }
        write_atomic(self.root / "results.json", json.dumps(results, indent=2) + "\n")
        (self.data_home / "opencode" / "auth.json").unlink(missing_ok=True)
        print(json.dumps(results, indent=2))
        print(f"[opencode-spike] results={self.root / 'results.json'}")

    def cleanup_auth(self) -> None:
        (self.data_home / "opencode" / "auth.json").unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=Path.home() / ".dungeory")
    parser.add_argument("--session", default="20261027-180325-6731")
    args = parser.parse_args()
    spike = OpenCodeSpike(home=args.home, session_id=args.session)
    try:
        spike.run()
    finally:
        spike.cleanup_auth()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
