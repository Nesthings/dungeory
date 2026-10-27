from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from dungeory.brain import load_brain
from dungeory.config import ProjectConfig, ResolvedSettings
from dungeory.errors import DungeoryError
from dungeory.fs import file_lock, write_atomic, write_json
from dungeory.gates.deterministic import CIResult, run_ci
from dungeory.github import GhClient, PRInfo
from dungeory.schemas import FeatureList
from dungeory.state import SessionState, Stage
from dungeory.store import SessionStore
from dungeory.worktree import WorktreeManager


def read_request_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            return parts[2].strip()
    return text


def render_pr_title(features: FeatureList) -> str:
    first = features.features[0]
    title = f"[dungeory] {first.id}: {first.title}"
    if len(features.features) > 1:
        title += f" (+{len(features.features) - 1})"
    return title[:120]


def render_pr_body(
    *,
    state: SessionState,
    project: ProjectConfig,
    features: FeatureList,
    specs: dict[str, str],
    ci: CIResult,
    request_text: str,
    brain_commit: str | None,
    brain_version: str | None,
) -> str:
    command_rows = "\n".join(
        f"| {result.name} | `{result.command}` | {result.exit_code} | {result.duration_s}s |"
        for result in ci.results
    )
    spec_blocks = "\n\n".join(
        f"### {feature.id}: {feature.title}\n\n{specs.get(feature.id, '')}"
        for feature in features.features
    )
    feature_list = "\n".join(
        f"- `{feature.id}` {feature.title} ({', '.join(feature.paths) or 'sin paths'})"
        for feature in features.features
    )
    return f"""## DUNGEORY

| Campo | Valor |
|---|---|
| Sesión | `{state.session_id}` |
| Proyecto | `{project.slug}` |
| Rama | `{state.branch}` |
| Iteración | {state.iteration} |
| Brain commit | `{brain_commit or 'n/a'}` |
| Brain versión | `{brain_version or 'n/a'}` |

Este PR es un **draft** generado por DUNGEORY. La revisión LLM y el gate humano se
ejecutan antes de marcarlo listo.

## Features aprobadas

{feature_list}

## CI determinista

| Comando | Línea | Exit | Duración |
|---|---|---|---|
{command_rows or '| — | — | — | — |'}

Resultado: **{'OK' if ci.ok else 'FALLÓ'}** en {ci.duration_s}s.

## Specs

{spec_blocks}

## Request original

{request_text}
"""


class Publisher:
    def __init__(
        self,
        *,
        store: SessionStore,
        project: ProjectConfig,
        settings: ResolvedSettings,
        gh: GhClient,
        git_bin: str = "git",
    ) -> None:
        self.store = store
        self.project = project
        self.settings = settings
        self.gh = gh
        self.git_bin = git_bin

    def _git(
        self,
        *args: str,
        cwd: Path,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        completed = subprocess.run(
            [self.git_bin, "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if check and completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise DungeoryError(f"git {' '.join(args)} failed: {detail}")
        return completed

    def _must_git(self, *args: str, cwd: Path) -> str:
        return self._git(*args, cwd=cwd).stdout.strip()

    def publish(self, state: SessionState) -> SessionState:
        if state.stage not in {Stage.REVIEWING, Stage.APPROVED}:
            raise DungeoryError(f"cannot publish from stage {state.stage.value}")
        if not state.branch:
            raise DungeoryError("session has no branch; run the builder first")
        self.store.append_event(
            state.project,
            state.session_id,
            "publish.queued",
            {"branch": state.branch, "iteration": state.iteration},
        )
        lock = self.store.project_dir(state.project) / ".publish.lock"
        with file_lock(lock):
            latest = self.store.load_state(state.project, state.session_id)
            return self._publish_locked(latest)

    def _publish_locked(self, state: SessionState) -> SessionState:
        if state.stage not in {Stage.REVIEWING, Stage.APPROVED}:
            raise DungeoryError(f"cannot publish from stage {state.stage.value}")
        if not state.branch:
            raise DungeoryError("session has no branch")
        session_dir = self.store.session_dir(state.project, state.session_id)
        worktree_path = session_dir / "worktree"
        manager = WorktreeManager(self.project.repo)
        manager.ensure(worktree_path, state.branch, self.project.base_branch)

        remote = self._git("remote", "get-url", "origin", cwd=self.project.repo, check=False)
        if remote.returncode != 0:
            raise DungeoryError("project repository has no origin remote")
        self._git(
            "fetch",
            "origin",
            f"+refs/heads/{self.project.base_branch}:refs/remotes/origin/{self.project.base_branch}",
            cwd=self.project.repo,
        )
        self.store.append_event(
            state.project,
            state.session_id,
            "publish.started",
            {"branch": state.branch, "head": manager.head(worktree_path)},
        )

        old_head = manager.head(worktree_path)
        rebase = self._git(
            "rebase", f"origin/{self.project.base_branch}", cwd=worktree_path, check=False
        )
        if rebase.returncode != 0:
            self._git("rebase", "--abort", cwd=worktree_path, check=False)
            reason = "rebase conflict against origin/" + self.project.base_branch
            state.transition(Stage.BLOCKED_HUMAN, reason=reason)
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                "publish.conflict",
                {"reason": reason, "head": old_head},
            )
            raise DungeoryError(reason)
        new_head = manager.head(worktree_path)
        if new_head != old_head:
            self.store.append_event(
                state.project,
                state.session_id,
                "publish.rebased",
                {"old_head": old_head, "new_head": new_head},
            )
        brain = load_brain(self.project.repo, self.project.brain_dir)
        if state.brain_version is not None and state.brain_version != brain.version:
            reason = "Brain changed before publishing"
            state.transition(Stage.BLOCKED_HUMAN, reason=reason)
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                "brain.changed",
                {"reason": reason},
            )
            raise DungeoryError(reason)

        ci = run_ci(
            worktree_path,
            self.project.commands,
            timeout_s=self.settings.limits.run_timeout_s,
        )
        ci_path = session_dir / "ci" / f"publish-{state.iteration}.json"
        write_json(ci_path, ci)
        if not ci.ok:
            reason = f"CI failed after rebase: {', '.join(ci.failed_commands) or 'unknown'}"
            if state.stage is Stage.REVIEWING:
                state.transition(Stage.REWORKING)
                event = "publish.ci_failed"
            else:
                state.transition(Stage.FAILED, reason=reason)
                event = "publish.ci_failed"
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                event,
                {"reason": reason, "ci_path": str(ci_path), "head": new_head},
            )
            raise DungeoryError(f"{reason}; see {ci_path}")
        self.store.append_event(
            state.project,
            state.session_id,
            "publish.ci_passed",
            {"ci_path": str(ci_path), "duration_s": ci.duration_s},
        )

        remote_branch = self._git(
            "ls-remote", "--heads", "origin", state.branch, cwd=self.project.repo
        ).stdout.strip()
        push = [
            "-c",
            "credential.helper=!gh auth git-credential",
            "push",
        ]
        if remote_branch:
            push.append("--force-with-lease")
        push.extend(["-u", "origin", state.branch])
        pushed = subprocess.run(
            [self.git_bin, "-C", str(worktree_path), *push],
            capture_output=True,
            text=True,
            check=False,
            env=os.environ.copy(),
        )
        if pushed.returncode != 0:
            detail = pushed.stderr.strip() or pushed.stdout.strip()
            self.store.append_event(
                state.project,
                state.session_id,
                "publish.push_failed",
                {"reason": detail[:2000], "head": new_head},
            )
            raise DungeoryError(f"git push failed: {detail}")
        self.store.append_event(
            state.project,
            state.session_id,
            "publish.pushed",
            {"branch": state.branch, "head": new_head},
        )

        features = self.store.load_features(state.project, state.session_id)
        specs = {
            feature.id: (session_dir / "specs" / f"{feature.id}.md").read_text(
                encoding="utf-8", errors="replace"
            )
            for feature in features.features
        }
        body = render_pr_body(
            state=state,
            project=self.project,
            features=features,
            specs=specs,
            ci=ci,
            request_text=read_request_text(session_dir / "request.md"),
            brain_commit=brain.commit,
            brain_version=brain.version,
        )
        body_path = session_dir / "pr-body.md"
        write_atomic(body_path, body)
        title = render_pr_title(features)
        existing = self.gh.find_open_pr(state.branch)
        if existing is None:
            pr: PRInfo = self.gh.create_draft(
                head=state.branch,
                base=self.project.base_branch,
                title=title,
                body_file=body_path,
            )
            event = "pr.opened"
        else:
            pr = self.gh.update(number=existing.number, title=title, body_file=body_path)
            event = "pr.updated"
        state.pr_url = pr.url
        state.pr_number = pr.number
        state.pr_draft = pr.is_draft
        state.pr_head = new_head
        state.pr_state = "OPEN"
        state.updated_at = datetime.now(UTC)
        ready = False
        if state.stage is Stage.APPROVED:
            pr = self.gh.mark_ready(pr.number)
            state.pr_draft = pr.is_draft
            state.transition(Stage.PR_OPENED)
            ready = True
        self.store.save_state(state)
        self.store.append_event(
            state.project,
            state.session_id,
            event,
            {
                "number": pr.number,
                "url": pr.url,
                "draft": pr.is_draft,
                "head": new_head,
                "iteration": state.iteration,
            },
        )
        if ready:
            self.store.append_event(
                state.project,
                state.session_id,
                "pr.ready",
                {"number": pr.number, "url": pr.url, "iteration": state.iteration},
            )
        return state
