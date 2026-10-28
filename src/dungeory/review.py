from __future__ import annotations

import json
from typing import Any

from dungeory.brain import load_brain
from dungeory.config import ProjectConfig, ResolvedSettings, RoleModel
from dungeory.errors import DungeoryError
from dungeory.fs import write_atomic, write_json
from dungeory.gates.human import HumanGate, assess_human_gate
from dungeory.github import GhClient, PRStatus
from dungeory.prompts import reviewer_prompt
from dungeory.runners.base import AgentRunner, RunConstraints, RunRequest
from dungeory.schemas import Review, RunResult, Verdict
from dungeory.state import SessionState, Stage
from dungeory.store import SessionStore
from dungeory.worktree import WorktreeManager

MAX_DIFF_CHARS = 120_000
REVIEW_ATTEMPTS = 2


def result_text(result: RunResult) -> str:
    if result.text:
        return result.text
    for event in reversed(result.events):
        if event.get("type") == "result" and isinstance(event.get("text"), str):
            return str(event["text"])
    return ""


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("review response did not contain a JSON object")
    try:
        payload = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"review response is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("review response must be a JSON object")
    return payload


def parse_review(text: str) -> Review:
    payload = extract_json_object(text)
    payload.setdefault("role", "code")
    return Review.model_validate(payload)


def diff_line_count(diff: str) -> int:
    count = 0
    for line in diff.splitlines():
        if line.startswith(("+++", "---")):
            continue
        if line.startswith(("+", "-")):
            count += 1
    return count


def comment_markdown(
    review: Review,
    verdict: Verdict,
    gate: HumanGate,
    *,
    iteration: int,
    provider: str,
    model: str,
) -> str:
    findings = (
        "\n".join(
            f"- **{finding.severity}** `{finding.file}"
            f"{':' + str(finding.line) if finding.line else ''}` — {finding.message}"
            for finding in review.findings
        )
        or "- Sin hallazgos."
    )
    return f"""## DUNGEORY review — iteración {iteration}

- Veredicto: **{review.verdict}**
- Modelo: `{provider}/{model}`
- Gate humano: **{'requerido' if gate.human_required else 'no requerido'}**
  {('(' + '; '.join(gate.reasons) + ')') if gate.reasons else ''}
- Diff: {gate.diff_lines} líneas

### Resumen

{review.summary or '(sin resumen)'}

### Hallazgos

{findings}
"""


class Reviewer:
    def __init__(
        self,
        *,
        store: SessionStore,
        project: ProjectConfig,
        settings: ResolvedSettings,
        runner: AgentRunner,
        gh: GhClient | None = None,
    ) -> None:
        self.store = store
        self.project = project
        self.settings = settings
        self.runner = runner
        self.gh = gh

    def _constraints(self, role: RoleModel) -> RunConstraints:
        limits = self.settings.limits
        return RunConstraints(
            max_turns=role.max_turns or min(limits.max_turns, 3),
            run_budget_s=role.run_budget_s or min(limits.run_budget_s, 300),
            timeout_s=role.timeout_s or limits.run_timeout_s,
        )

    def _block(self, state: SessionState, reason: str, event: str) -> None:
        state.transition(Stage.BLOCKED_HUMAN, reason=reason)
        self.store.save_state(state)
        self.store.append_event(
            state.project,
            state.session_id,
            event,
            {"reason": reason, "iteration": state.iteration},
        )

    def review(self, state: SessionState) -> SessionState:
        if state.stage is not Stage.REVIEWING:
            raise DungeoryError(f"cannot review from stage {state.stage.value}")
        session_dir = self.store.session_dir(state.project, state.session_id)
        manager = WorktreeManager(self.project.repo)
        worktree = session_dir / "worktree"
        if not worktree.is_dir():
            raise DungeoryError("session has no worktree; run the builder first")
        base_ref = manager.resolve_base(self.project.base_branch)
        diff = manager.diff(worktree, base_ref)
        if not diff.strip():
            self._block(state, "nothing to review: diff is empty", "review.empty")
            raise DungeoryError("nothing to review: diff is empty")
        if len(diff) > MAX_DIFF_CHARS:
            reason = f"diff is too large to review ({len(diff)} characters)"
            self._block(state, reason, "review.diff_too_large")
            raise DungeoryError(reason)
        changed_paths = manager.changed_paths(worktree, base_ref)
        diff_stat = manager.diff_stat(worktree, base_ref)
        brain = load_brain(self.project.repo, self.project.brain_dir)
        if (
            state.brain_version is not None
            and state.brain_version != brain.version
        ):
            reason = "Brain changed during the session"
            self._block(state, reason, "brain.changed")
            raise DungeoryError(reason)
        state.brain_version = brain.version
        features = self.store.load_features(state.project, state.session_id)
        specs = {
            feature.id: (session_dir / "specs" / f"{feature.id}.md").read_text(
                encoding="utf-8", errors="replace"
            )
            for feature in features.features
        }
        prompt = reviewer_prompt(
            project=self.project.slug,
            iteration=state.iteration,
            features=features,
            specs=specs,
            diff=diff,
            diff_stat=diff_stat,
            changed_paths=changed_paths,
            brain=brain,
        )
        review_role = self.settings.roles.for_role("code")
        model = review_role.model
        review: Review | None = None
        raw = ""
        errors: list[str] = []
        for _ in range(REVIEW_ATTEMPTS):
            attempt_prompt = prompt
            if errors:
                attempt_prompt += (
                    "\n\nLa respuesta anterior no pasó la validación. Corrige el JSON:\n- "
                    + "\n- ".join(errors)
                )
            result = self.runner.run(
                RunRequest(
                    role="code",
                    provider=review_role.provider,
                    model=review_role.model,
                    fallbacks=tuple(review_role.fallbacks),
                    permissions=tuple(review_role.permissions),
                    toolsets="none",
                    prompt=attempt_prompt,
                    cwd=worktree,
                    constraints=self._constraints(review_role),
                )
            )
            if result.exit_code != 0:
                reason = f"reviewer exited with {result.exit_code}"
                self._block(state, reason, "review.run_failed")
                raise DungeoryError(
                    f"{reason}; see transcripts/reviewer"
                )
            raw = result_text(result)
            try:
                review = parse_review(raw)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            write_atomic(session_dir / "reviews" / f"code-{state.iteration}.raw.txt", raw)
            write_json(session_dir / "reviews" / f"code-{state.iteration}.json", review)
            break
        if review is None:
            reason = "reviewer did not return a valid review: " + "; ".join(errors)
            self._block(state, reason[:2000], "review.invalid")
            raise DungeoryError(reason[:2000])

        verdict = Verdict.from_reviews(
            [review],
            iteration=state.iteration,
            max_iterations=state.max_iterations,
        )
        gate = assess_human_gate(
            self.project,
            changed_paths,
            diff_line_count(diff),
        )
        verdict_path = session_dir / "verdicts" / f"{state.iteration}.json"
        write_json(
            verdict_path,
            {
                "review": review.model_dump(mode="json"),
                "verdict": verdict.model_dump(mode="json"),
                "human_gate": gate.model_dump(mode="json"),
                "diff": {
                    "chars": len(diff),
                    "lines": diff_line_count(diff),
                    "paths": changed_paths,
                },
                "backend": review_role.backend,
                "context": review_role.context,
                "permissions": review_role.permissions,
                "provider": review_role.provider,
                "model": model,
                "fallbacks": [target.model_dump() for target in review_role.fallbacks],
                "attempts": result.attempts,
            },
        )
        state.review_verdict = review.verdict
        state.human_required = gate.human_required

        comment = comment_markdown(
            review,
            verdict,
            gate,
            iteration=state.iteration,
            provider=review_role.provider,
            model=model,
        )
        comment_path = session_dir / "reviews" / f"code-{state.iteration}.md"
        write_atomic(comment_path, comment)
        if state.pr_number is not None and self.gh is not None:
            try:
                self.gh.comment(state.pr_number, comment_path)
            except DungeoryError as exc:
                self.store.append_event(
                    state.project,
                    state.session_id,
                    "review.comment_failed",
                    {"reason": str(exc)[:2000]},
                )

        if not verdict.approved:
            if verdict.next_action == "rework":
                state.transition(Stage.REWORKING)
                event = "review.failed"
                action = "run `dungeory run` and publish again"
            else:
                state.transition(
                    Stage.BLOCKED_HUMAN,
                    reason=f"review iteration limit reached ({state.max_iterations})",
                )
                event = "review.escalated"
                action = "human review required"
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                event,
                {
                    "verdict": review.verdict,
                    "blocking": len(verdict.blocking_findings),
                    "review_path": str(session_dir / "reviews" / f"code-{state.iteration}.json"),
                    "verdict_path": str(verdict_path),
                    "next_action": verdict.next_action,
                    "iteration": state.iteration,
                },
            )
            raise DungeoryError(
                f"review {review.verdict}: {len(verdict.blocking_findings)} blocking findings; "
                f"{action}"
            )

        state.transition(Stage.APPROVED)
        self.store.save_state(state)
        self.store.append_event(
            state.project,
            state.session_id,
            "review.passed",
            {
                "verdict": review.verdict,
                "findings": len(review.findings),
                "human_required": gate.human_required,
                "gate_reasons": gate.reasons,
                "review_path": str(session_dir / "reviews" / f"code-{state.iteration}.json"),
                "verdict_path": str(verdict_path),
                "iteration": state.iteration,
            },
        )
        if state.pr_number is not None and self.gh is not None:
            try:
                pr = self.gh.mark_ready(state.pr_number)
            except DungeoryError as exc:
                self.store.append_event(
                    state.project,
                    state.session_id,
                    "review.ready_failed",
                    {"reason": str(exc)[:2000]},
                )
                raise
            state.pr_draft = pr.is_draft
            state.pr_state = "OPEN"
            state.transition(Stage.PR_OPENED)
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                "pr.ready",
                {
                    "number": pr.number,
                    "url": pr.url,
                    "human_required": gate.human_required,
                    "iteration": state.iteration,
                },
            )
        return state


class PRSync:
    def __init__(self, *, store: SessionStore, gh: GhClient) -> None:
        self.store = store
        self.gh = gh

    def sync(self, state: SessionState) -> SessionState:
        if state.stage is not Stage.PR_OPENED:
            raise DungeoryError(f"cannot sync PR from stage {state.stage.value}")
        if state.pr_number is None:
            raise DungeoryError("session has no PR number")
        status: PRStatus = self.gh.status(state.pr_number)
        state.pr_state = status.state
        if status.merged:
            state.transition(Stage.DONE)
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                "pr.merged",
                {"number": status.number, "url": status.url, "state": status.state},
            )
        elif status.closed:
            state.transition(Stage.BLOCKED_HUMAN, reason="PR was closed without merging")
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                "pr.closed",
                {"number": status.number, "url": status.url},
            )
        else:
            self.store.save_state(state)
            self.store.append_event(
                state.project,
                state.session_id,
                "pr.synced",
                {"number": status.number, "url": status.url, "state": status.state},
            )
        return state
