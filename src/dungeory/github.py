from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dungeory.errors import DungeoryError


@dataclass(frozen=True)
class PRInfo:
    number: int
    url: str
    is_draft: bool

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> PRInfo:
        return cls(
            number=int(payload["number"]),
            url=str(payload["url"]),
            is_draft=bool(payload.get("isDraft", False)),
        )


@dataclass(frozen=True)
class PRStatus:
    number: int
    url: str
    state: str
    is_draft: bool

    @property
    def merged(self) -> bool:
        return self.state.upper() == "MERGED"

    @property
    def closed(self) -> bool:
        return self.state.upper() == "CLOSED"

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> PRStatus:
        return cls(
            number=int(payload["number"]),
            url=str(payload["url"]),
            state=str(payload["state"]),
            is_draft=bool(payload.get("isDraft", False)),
        )


class GhClient:
    def __init__(
        self,
        *,
        gh_bin: str | None = None,
        repo: str | None = None,
        cwd: Path | None = None,
    ) -> None:
        self.gh_bin = gh_bin or shutil.which("gh") or "gh"
        self.repo = repo
        self.cwd = cwd

    def _run(
        self,
        args: list[str],
        *,
        with_repo: bool = True,
        input_text: str | None = None,
    ) -> str:
        command = [self.gh_bin, *args]
        if self.repo and with_repo:
            command.extend(["--repo", self.repo])
        try:
            completed = subprocess.run(
                command,
                cwd=self.cwd,
                env=os.environ.copy(),
                input=input_text,
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise DungeoryError(f"gh binary not found: {self.gh_bin}") from exc
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise DungeoryError(f"gh {' '.join(args[:2])} failed: {detail}")
        return completed.stdout.strip()

    def view(self, number: int) -> PRInfo:
        output = self._run(
            ["pr", "view", str(number), "--json", "number,url,isDraft"]
        )
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            raise DungeoryError(f"gh pr view returned invalid JSON: {exc}") from exc
        return PRInfo.from_payload(payload)

    def find_open_pr(self, head: str) -> PRInfo | None:
        output = self._run(
            [
                "pr",
                "list",
                "--head",
                head,
                "--state",
                "open",
                "--json",
                "number,url,isDraft",
            ]
        )
        try:
            payload = json.loads(output or "[]")
        except json.JSONDecodeError as exc:
            raise DungeoryError(f"gh pr list returned invalid JSON: {exc}") from exc
        if not isinstance(payload, list) or not payload:
            return None
        return PRInfo.from_payload(payload[0])

    def create_draft(
        self,
        *,
        head: str,
        base: str,
        title: str,
        body_file: Path,
    ) -> PRInfo:
        output = self._run(
            [
                "pr",
                "create",
                "--draft",
                "--base",
                base,
                "--head",
                head,
                "--title",
                title,
                "--body-file",
                str(body_file),
            ]
        )
        url = output.splitlines()[-1].strip() if output else ""
        if "/pull/" not in url:
            raise DungeoryError(f"unexpected gh pr create output: {output!r}")
        number = int(url.rstrip("/").rsplit("/", 1)[-1])
        return self.view(number)

    def update(
        self,
        *,
        number: int,
        title: str,
        body_file: Path,
    ) -> PRInfo:
        repo = self.repo or "{owner}/{repo}"
        payload = {
            "title": title,
            "body": body_file.read_text(encoding="utf-8", errors="replace"),
        }
        self._run(
            [
                "api",
                "--method",
                "PATCH",
                f"repos/{repo}/pulls/{number}",
                "--input",
                "-",
            ],
            with_repo=False,
            input_text=json.dumps(payload),
        )
        return self.view(number)

    def mark_ready(self, number: int) -> PRInfo:
        self._run(["pr", "ready", str(number)])
        return self.view(number)

    def status(self, number: int) -> PRStatus:
        output = self._run(
            ["pr", "view", str(number), "--json", "number,url,state,isDraft"]
        )
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            raise DungeoryError(f"gh pr view returned invalid JSON: {exc}") from exc
        return PRStatus.from_payload(payload)

    def comment(self, number: int, body_file: Path) -> None:
        self._run(["pr", "comment", str(number), "--body-file", str(body_file)])
