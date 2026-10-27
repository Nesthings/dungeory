from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass
from pathlib import Path

from dungeory.errors import DungeoryError

DEFAULT_MAX_CHARS = 60_000


@dataclass(frozen=True)
class BrainContext:
    root: Path
    commit: str
    version: str
    files: tuple[str, ...]
    text: str

    @property
    def empty(self) -> bool:
        return not self.files


def git_head(repo: Path) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise DungeoryError(f"repository has no HEAD: {completed.stderr.strip()}")
    return completed.stdout.strip()


def load_brain(
    repo: Path,
    brain_dir: str = "brain",
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> BrainContext:
    commit = git_head(repo)
    root = repo / brain_dir
    digest = hashlib.sha256()
    if not root.is_dir():
        return BrainContext(
            root=root,
            commit=commit,
            version=digest.hexdigest(),
            files=(),
            text="",
        )
    candidates: list[Path] = []
    stack = root / "stack.md"
    if stack.is_file():
        candidates.append(stack)
    adr_dir = root / "adr"
    if adr_dir.is_dir():
        candidates.extend(sorted(adr_dir.glob("*.md")))
    sections: list[str] = []
    files: list[str] = []
    total = 0
    for path in candidates:
        relative = path.relative_to(repo).as_posix()
        content = path.read_text(encoding="utf-8", errors="replace").strip()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(content.encode("utf-8"))
        digest.update(b"\0")
        section = f"## {relative}\n\n{content}\n"
        if total + len(section) > max_chars:
            sections.append(
                f"## {relative}\n\n[truncated: Brain exceeds {max_chars} characters]\n"
            )
            files.append(relative)
            break
        sections.append(section)
        files.append(relative)
        total += len(section)
    return BrainContext(
        root=root,
        commit=commit,
        version=digest.hexdigest(),
        files=tuple(files),
        text="\n".join(sections).strip(),
    )
