from __future__ import annotations

from pathlib import Path

from dungeory.brain import load_brain
from dungeory.config import ProjectConfig, ResolvedSettings, RoleModel
from dungeory.errors import DungeoryError
from dungeory.fs import write_json
from dungeory.gates.deterministic import CIResult, run_ci
from dungeory.prompts import builder_prompt, spec_writer_prompt
from dungeory.runners.base import AgentRunner, RunConstraints, RunRequest
from dungeory.schemas import FeatureList
from dungeory.state import RESUMABLE_STAGES, SessionState, Stage
from dungeory.store import SessionStore
from dungeory.worktree import Worktree, WorktreeManager


class Pipeline:
    def __init__(
        self,
        *,
        store: SessionStore,
        project: ProjectConfig,
        settings: ResolvedSettings,
        runner: AgentRunner,
    ) -> None:
        self.store = store
        self.project = project
        self.settings = settings
        self.runner = runner

    def run(self, state: SessionState) -> SessionState:
        if state.stage is Stage.RECEIVED:
            return self.run_spec(state)
        if state.stage is Stage.SPEC_DRAFTED:
            raise DungeoryError("features are pending approval; run `dungeory approve`")
        if state.stage in {
            Stage.SPEC_APPROVED,
            Stage.BUILDING,
            Stage.CI_RUNNING,
            Stage.REWORKING,
        }:
            return self.run_build(state)
        if state.stage is Stage.REVIEWING:
            raise DungeoryError("waiting for the code reviewer (M4); no automatic step left")
        if state.stage in RESUMABLE_STAGES:
            raise DungeoryError(f"session is {state.stage.value}; resume it first")
        raise DungeoryError(f"session is {state.stage.value}; nothing to run")

    def _constraints(self, role: RoleModel) -> RunConstraints:
        limits = self.settings.limits
        return RunConstraints(
            max_turns=role.max_turns or limits.max_turns,
            run_budget_s=role.run_budget_s or limits.run_budget_s,
            timeout_s=role.timeout_s or limits.run_timeout_s,
        )

    def _save_event(self, state: SessionState, event: str, data: dict[str, object]) -> None:
        self.store.save_state(state)
        self.store.append_event(state.project, state.session_id, event, data)

    def _fail(self, state: SessionState, reason: str, event: str) -> None:
        state.transition(Stage.FAILED, reason=reason)
        self._save_event(state, event, {"reason": reason, "stage": state.stage.value})

    def run_spec(self, state: SessionState) -> SessionState:
        if state.stage is not Stage.RECEIVED:
            raise DungeoryError(f"spec writer needs received, got {state.stage.value}")
        session_dir = self.store.session_dir(state.project, state.session_id)
        self._clear_spec_artifacts(session_dir)
        brain = load_brain(self.project.repo, self.project.brain_dir)
        state.brain_commit = brain.commit
        state.brain_version = brain.version
        spec_role = self.settings.roles.for_role("spec-writer")
        self.store.append_event(
            state.project,
            state.session_id,
            "spec.started",
            {
                "brain_commit": brain.commit,
                "brain_files": list(brain.files),
                "backend": spec_role.backend,
                "context": spec_role.context,
                "permissions": spec_role.permissions,
                "provider": spec_role.provider,
                "model": spec_role.model,
                "fallbacks": [target.model_dump() for target in spec_role.fallbacks],
            },
        )
        request_path = session_dir / "request.md"
        errors: list[str] = []
        attempts = 2
        for attempt in range(1, attempts + 1):
            prompt = spec_writer_prompt(
                project=self.project.slug,
                request_path=str(request_path),
                brain=brain,
            )
            if errors:
                prompt += (
                    "\n\nLa ejecución anterior no pasó la validación. Corrige estos "
                    "problemas y vuelve a escribir los archivos:\n- "
                    + "\n- ".join(errors)
                )
            result = self.runner.run(
                RunRequest(
                    role="spec-writer",
                    provider=spec_role.provider,
                    model=spec_role.model,
                    fallbacks=tuple(spec_role.fallbacks),
                    permissions=tuple(spec_role.permissions),
                    toolsets="file",
                    prompt=prompt,
                    cwd=session_dir,
                    constraints=self._constraints(spec_role),
                )
            )
            if result.exit_code != 0:
                self._fail(
                    state,
                    f"spec writer exited with {result.exit_code}",
                    "spec.failed",
                )
                raise DungeoryError(
                    f"spec writer failed with exit code {result.exit_code}; "
                    "see transcripts/spec-writer"
                )
            blocked = session_dir / "blocked.md"
            if blocked.is_file():
                reason = blocked.read_text(encoding="utf-8").strip()[:2000]
                state.transition(Stage.BLOCKED_HUMAN, reason=reason or "spec blocked")
                self._save_event(
                    state,
                    "spec.blocked",
                    {"reason": reason, "attempt": attempt},
                )
                raise DungeoryError(f"spec writer reported a conflict: {reason}")
            errors = self._validate_spec(session_dir)
            if not errors:
                features = self.store.load_features(state.project, state.session_id)
                state.transition(Stage.SPEC_DRAFTED)
                self._save_event(
                    state,
                    "spec.drafted",
                    {
                        "features": features.ids(),
                        "brain_commit": brain.commit,
                        "attempt": attempt,
                    },
                )
                return state
        reason = "; ".join(errors)
        state.transition(Stage.BLOCKED_HUMAN, reason=f"invalid spec: {reason}"[:2000])
        self._save_event(
            state,
            "spec.invalid",
            {"errors": errors, "attempts": attempts},
        )
        raise DungeoryError(f"spec writer produced invalid artifacts: {reason}")

    def _clear_spec_artifacts(self, session_dir: Path) -> None:
        for path in (
            session_dir / "features.json",
            session_dir / "blocked.md",
        ):
            path.unlink(missing_ok=True)
        specs = session_dir / "specs"
        for path in specs.glob("*.md"):
            path.unlink()

    def _validate_spec(self, session_dir: Path) -> list[str]:
        errors: list[str] = []
        features_path = session_dir / "features.json"
        if not features_path.is_file():
            return ["falta features.json"]
        try:
            features = FeatureList.model_validate_json(features_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            return [f"features.json inválido: {exc}"]
        for feature in features.features:
            spec = session_dir / "specs" / f"{feature.id}.md"
            if not spec.is_file() or not spec.read_text(encoding="utf-8", errors="replace").strip():
                errors.append(f"falta la spec no vacía specs/{feature.id}.md")
        return errors

    def _load_specs(self, session_dir: Path, features: FeatureList) -> dict[str, str]:
        specs: dict[str, str] = {}
        for feature in features.features:
            path = session_dir / "specs" / f"{feature.id}.md"
            if not path.is_file():
                raise DungeoryError(f"missing spec for {feature.id}: {path}")
            specs[feature.id] = path.read_text(encoding="utf-8", errors="replace")
        return specs

    def run_build(self, state: SessionState) -> SessionState:
        session_dir = self.store.session_dir(state.project, state.session_id)
        features = self.store.load_features(state.project, state.session_id)
        if state.approved_features and set(state.approved_features) != set(features.ids()):
            raise DungeoryError("approved feature list no longer matches features.json")
        if not state.approved_features:
            raise DungeoryError("feature list has not been approved")
        brain = load_brain(self.project.repo, self.project.brain_dir)
        if state.brain_version is not None and state.brain_version != brain.version:
            reason = (
                "Brain changed during the session "
                f"({state.brain_version[:12]} -> {brain.version[:12]})"
            )
            state.transition(Stage.BLOCKED_HUMAN, reason=reason)
            self._save_event(state, "brain.changed", {"reason": reason})
            raise DungeoryError(reason)
        state.brain_commit = brain.commit
        state.brain_version = brain.version
        specs = self._load_specs(session_dir, features)
        manager = WorktreeManager(self.project.repo)
        branch = f"dungeory/{state.session_id}"
        worktree_path = session_dir / "worktree"
        worktree = manager.ensure(worktree_path, branch, self.project.base_branch)
        state.branch = branch

        if state.stage is Stage.REWORKING or state.stage is Stage.SPEC_APPROVED:
            state.transition(Stage.BUILDING)
        self.store.save_state(state)

        if state.stage is Stage.BUILDING:
            builder_role = self.settings.roles.for_role("builder")
            self.store.append_event(
                state.project,
                state.session_id,
                "build.started",
                {
                    "branch": branch,
                    "iteration": state.iteration,
                    "backend": builder_role.backend,
                    "context": builder_role.context,
                    "permissions": builder_role.permissions,
                    "provider": builder_role.provider,
                    "model": builder_role.model,
                    "fallbacks": [target.model_dump() for target in builder_role.fallbacks],
                },
            )
            prompt = builder_prompt(
                project=self.project.slug,
                branch=branch,
                features=features,
                specs=specs,
                brain=brain,
                commands=self.project.commands,
                iteration=state.iteration,
            )
            result = self.runner.run(
                RunRequest(
                    role="builder",
                    provider=builder_role.provider,
                    model=builder_role.model,
                    fallbacks=tuple(builder_role.fallbacks),
                    permissions=tuple(builder_role.permissions),
                    toolsets="file,terminal",
                    prompt=prompt,
                    cwd=worktree.path,
                    constraints=self._constraints(builder_role),
                )
            )
            if result.exit_code != 0:
                self._fail(
                    state,
                    f"builder exited with {result.exit_code}",
                    "build.failed",
                )
                raise DungeoryError(
                    f"builder failed with exit code {result.exit_code}; "
                    "see transcripts/builder"
                )
            changed = manager.changed_paths(worktree.path, self.project.base_branch)
            if not changed:
                self._fail(state, "builder made no changes", "build.failed")
                raise DungeoryError("builder made no changes in the worktree")
            forbidden = self._brain_paths(changed)
            if forbidden:
                reason = f"builder modified the Brain: {', '.join(forbidden[:5])}"
                self._fail(state, reason, "brain.violation")
                raise DungeoryError(reason)
            commit = manager.commit_all(
                worktree.path,
                f"dungeory: {state.session_id} iteration {state.iteration}",
            )
            head = manager.head(worktree.path)
            self.store.append_event(
                state.project,
                state.session_id,
                "build.committed",
                {
                    "commit": commit or head,
                    "head": head,
                    "changed_paths": changed[:50],
                    "path_count": len(changed),
                    "duration_s": result.duration_s,
                    "provider": result.provider,
                    "model": result.model,
                    "backend": result.backend,
                    "attempts": result.attempts,
                    "iteration": state.iteration,
                },
            )
            state.transition(Stage.CI_RUNNING)
            self.store.save_state(state)
        elif state.stage is Stage.CI_RUNNING:
            self.store.append_event(
                state.project,
                state.session_id,
                "ci.resumed",
                {"iteration": state.iteration},
            )

        return self._run_ci(state, worktree, manager)

    def _brain_paths(self, paths: list[str]) -> list[str]:
        brain = self.project.brain_dir.strip("/")
        forbidden: list[str] = []
        for path in paths:
            cleaned = path.strip("/")
            if cleaned == brain or cleaned.startswith(brain + "/"):
                forbidden.append(path)
        return forbidden

    def _run_ci(
        self,
        state: SessionState,
        worktree: Worktree,
        manager: WorktreeManager,
    ) -> SessionState:
        self.store.append_event(
            state.project,
            state.session_id,
            "ci.started",
            {"iteration": state.iteration, "commit": manager.head(worktree.path)},
        )
        result: CIResult = run_ci(
            worktree.path,
            self.project.commands,
            timeout_s=self.settings.limits.run_timeout_s,
        )
        session_dir = self.store.session_dir(state.project, state.session_id)
        ci_path = session_dir / "ci" / f"{state.iteration}.json"
        write_json(ci_path, result)
        if not result.ok:
            failed = ", ".join(result.failed_commands) or "unknown"
            reason = f"CI failed in iteration {state.iteration}: {failed}"
            if state.iteration >= state.max_iterations:
                state.transition(Stage.BLOCKED_HUMAN, reason=reason)
                event = "ci.escalated"
            else:
                state.transition(Stage.REWORKING)
                event = "ci.failed"
            self._save_event(
                state,
                event,
                {
                    "reason": reason,
                    "failed_commands": result.failed_commands,
                    "ci_path": str(ci_path),
                    "iteration": state.iteration,
                },
            )
            raise DungeoryError(f"{reason}; see {ci_path}")
        state.transition(Stage.REVIEWING)
        self._save_event(
            state,
            "ci.passed",
            {
                "iteration": state.iteration,
                "ci_path": str(ci_path),
                "duration_s": result.duration_s,
                "command_count": len(result.results),
            },
        )
        return state
