from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from dungeory.brain import BrainContext, load_brain
from dungeory.cast import CAST, cast
from dungeory.config import ProjectConfig
from dungeory.errors import DungeoryError, StoreError
from dungeory.gates.deterministic import CIResult
from dungeory.publish import read_request_text
from dungeory.schemas import FeatureList, Review
from dungeory.state import SessionState, Stage
from dungeory.store import SessionStore


class Status(StrEnum):
    OK = "ok"
    RUNNING = "running"
    WAITING = "waiting"
    BLOCKED = "blocked"
    FAILED = "failed"
    PENDING = "pending"


@dataclass(frozen=True)
class ModuleView:
    key: str
    title: str
    role: str
    status: Status
    body: str


@dataclass(frozen=True)
class DashboardView:
    project: str
    session_id: str | None
    stage: str
    status_bar: str
    brain: ModuleView
    modules: dict[str, ModuleView] = field(default_factory=dict)


STAGE_LABELS = {
    Stage.RECEIVED: "Recibido",
    Stage.SPEC_DRAFTED: "Spec escrita",
    Stage.SPEC_APPROVED: "Spec aprobada",
    Stage.BUILDING: "Construyendo",
    Stage.CI_RUNNING: "CI",
    Stage.REVIEWING: "En revisión",
    Stage.REWORKING: "Rework",
    Stage.APPROVED: "Aprobado",
    Stage.PR_OPENED: "PR listo",
    Stage.DONE: "Done",
    Stage.BLOCKED_HUMAN: "Bloqueado",
    Stage.FAILED: "Falló",
    Stage.INTERRUPTED: "Interrumpido",
}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _select_state(
    store: SessionStore,
    project: ProjectConfig,
    session_id: str | None,
) -> SessionState | None:
    if session_id is not None:
        return store.load_state(project.slug, session_id)
    sessions = store.list_sessions(project.slug)
    if not sessions:
        return None
    return max(sessions, key=lambda item: item.updated_at)


def _request_meta(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        key, _, value = line.partition(":")
        if key.strip():
            meta[key.strip()] = value.strip().strip("\"'")
    return meta


def _features(store: SessionStore, state: SessionState) -> FeatureList | None:
    try:
        return store.load_features(state.project, state.session_id)
    except StoreError:
        return None


def _latest_ci(session_dir: Path, iteration: int) -> CIResult | None:
    ci_dir = session_dir / "ci"
    candidates = [ci_dir / f"publish-{iteration}.json", ci_dir / f"{iteration}.json"]
    if ci_dir.is_dir():
        candidates.extend(
            sorted(ci_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        )
    seen: set[Path] = set()
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        payload = _read_json(path)
        if payload is None:
            continue
        try:
            return CIResult.model_validate(payload)
        except ValueError:
            continue
    return None


def _latest_review(session_dir: Path, iteration: int) -> Review | None:
    reviews_dir = session_dir / "reviews"
    candidates = [reviews_dir / f"code-{iteration}.json"]
    if reviews_dir.is_dir():
        candidates.extend(
            sorted(
                reviews_dir.glob("code-*.json"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
        )
    seen: set[Path] = set()
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        payload = _read_json(path)
        if payload is None:
            continue
        try:
            return Review.model_validate(payload)
        except ValueError:
            continue
    return None


def _last_build_commit(store: SessionStore, state: SessionState) -> str | None:
    for event in reversed(store.read_events(state.project, state.session_id)):
        if event.type == "build.committed":
            commit = event.data.get("commit") or event.data.get("head")
            if isinstance(commit, str):
                return commit
    return None


def _brain_view(brain: BrainContext | None, error: str | None) -> ModuleView:
    if error is not None:
        return ModuleView(
            key="brain",
            title=cast("brain").title,
            role=cast("brain").role,
            status=Status.FAILED,
            body=f"No se pudo cargar el Brain:\n{error}",
        )
    if brain is None or brain.empty:
        return ModuleView(
            key="brain",
            title=cast("brain").title,
            role=cast("brain").role,
            status=Status.WAITING,
            body="Brain vacío: no hay stack.md ni ADRs.",
        )
    files = "\n".join(f"  - {name}" for name in brain.files)
    header = (
        f"commit {brain.commit[:12]}  ·  versión {brain.version[:12]}\n"
        f"archivos:\n{files}\n\n"
    )
    body = header + brain.text
    return ModuleView(
        key="brain",
        title=cast("brain").title,
        role=cast("brain").role,
        status=Status.OK,
        body=body,
    )


def _stage_failure(state: SessionState | None) -> Status | None:
    if state is None:
        return None
    if state.stage is Stage.BLOCKED_HUMAN:
        return Status.BLOCKED
    if state.stage in {Stage.FAILED, Stage.INTERRUPTED}:
        return Status.FAILED
    return None


def build_dashboard(
    store: SessionStore,
    project: ProjectConfig,
    session_id: str | None = None,
) -> DashboardView:
    state = _select_state(store, project, session_id)
    try:
        brain = load_brain(project.repo, project.brain_dir)
        brain_error = None
    except DungeoryError as exc:
        brain = None
        brain_error = str(exc)
    brain_module = _brain_view(brain, brain_error)

    if state is None:
        modules = {
            key: ModuleView(
                key,
                CAST[key].title,
                CAST[key].role,
                Status.WAITING,
                "Sin sesión.",
            )
            for key in (
                "entrada",
                "spec",
                "builder",
                "security",
                "ux",
                "ui",
                "code",
                "approver",
            )
        }
        return DashboardView(
            project=project.slug,
            session_id=None,
            stage="sin sesión",
            status_bar=f"{project.slug}  ·  sin sesiones  ·  q salir",
            brain=brain_module,
            modules=modules,
        )

    session_dir = store.session_dir(state.project, state.session_id)
    features = _features(store, state)
    ci = _latest_ci(session_dir, state.iteration)
    review = _latest_review(session_dir, state.iteration)
    verdict_payload = _read_json(session_dir / "verdicts" / f"{state.iteration}.json") or {}
    review_model = ""
    if isinstance(verdict_payload, dict):
        model_name = str(verdict_payload.get("model", ""))
        provider = str(verdict_payload.get("provider", ""))
        review_model = f"{provider}/{model_name}" if provider and model_name else model_name
    commit = _last_build_commit(store, state)
    meta = _request_meta(session_dir / "request.md")
    request_text = (
        read_request_text(session_dir / "request.md")
        if (session_dir / "request.md").is_file()
        else ""
    )
    failure = _stage_failure(state)
    stage_label = STAGE_LABELS.get(state.stage, state.stage.value)

    entry_body = (
        f"fuente: {meta.get('source', 'cli')}  ·  trusted: {meta.get('trusted', 'true')}\n\n"
        f"{request_text[:700] or '(request vacío)'}"
    )
    entry_status = Status.OK if request_text else Status.WAITING

    if features is not None:
        spec_lines = "\n".join(
            f"  {feature.id}  {feature.title}" for feature in features.features
        )
        spec_status = Status.OK
        spec_body = f"{len(features.features)} features\n{spec_lines}"
    else:
        spec_status = (
            Status.RUNNING if state.stage is Stage.RECEIVED else Status.WAITING
        )
        spec_body = (
            "Esperando al Spec Writer..."
            if state.stage is Stage.RECEIVED
            else "Sin features."
        )

    builder_status = Status.WAITING
    builder_lines: list[str] = []
    if state.branch:
        builder_lines.append(f"rama: {state.branch}")
    if commit:
        builder_lines.append(f"commit: {commit[:12]}")
        builder_status = Status.OK
    if ci is not None:
        result = "OK" if ci.ok else "FALLÓ"
        builder_lines.append(f"CI: {result}  ·  {ci.duration_s}s")
        builder_status = Status.OK if ci.ok else Status.FAILED
    if state.stage in {Stage.BUILDING, Stage.CI_RUNNING}:
        builder_status = Status.RUNNING
        builder_lines.append("Builder/CI en curso")
    if state.stage is Stage.REWORKING:
        builder_status = Status.RUNNING
        builder_lines.append(f"rework iteración {state.iteration}")
    if not builder_lines:
        builder_lines.append("Sin build todavía.")

    code_status = Status.WAITING
    if review is not None:
        code_status = Status.OK if review.verdict == "pass" else Status.FAILED
        findings = len(review.findings)
        code_body = (
            f"veredicto: {review.verdict}  ·  {findings} hallazgos\n"
            f"modelo: {review_model or 'n/a'}\n\n"
            f"{review.summary[:700]}"
        )
    elif state.stage is Stage.REVIEWING:
        code_status = Status.RUNNING
        code_body = "Revisión pendiente."
    else:
        code_body = "Sin revisión todavía."
    if state.review_verdict is not None and review is None:
        code_body = f"veredicto guardado: {state.review_verdict}"

    approver_status = Status.WAITING
    approver_lines: list[str] = []
    if state.review_verdict:
        approver_lines.append(f"review: {state.review_verdict}")
    if state.human_required is not None:
        approver_lines.append(
            f"gate humano: {'requerido' if state.human_required else 'no requerido'}"
        )
    if state.pr_number is not None:
        state_pr = "draft" if state.pr_draft else "listo"
        approver_lines.append(
            f"PR #{state.pr_number}  ·  {state_pr}  ·  {state.pr_state or 'OPEN'}"
        )
        approver_status = Status.RUNNING if state.pr_draft else Status.OK
    if state.stage is Stage.APPROVED:
        approver_status = Status.RUNNING
        approver_lines.append("aprobado; falta publicar el PR")
    if state.stage is Stage.PR_OPENED:
        approver_status = Status.OK
        approver_lines.append("esperando merge humano")
    if state.stage is Stage.DONE:
        approver_status = Status.OK
        approver_lines.append("mergeado")
    if not approver_lines:
        approver_lines.append("Sin decisión todavía.")

    pending_body = "Pendiente para una fase posterior."
    modules = {
        "entrada": ModuleView(
            "entrada", CAST["entrada"].title, CAST["entrada"].role, entry_status, entry_body
        ),
        "spec": ModuleView("spec", CAST["spec"].title, CAST["spec"].role, spec_status, spec_body),
        "builder": ModuleView(
            "builder",
            CAST["builder"].title,
            CAST["builder"].role,
            builder_status,
            "\n".join(builder_lines),
        ),
        "security": ModuleView(
            "security",
            CAST["security"].title,
            CAST["security"].role,
            Status.PENDING,
            "Revisor de seguridad\n" + pending_body,
        ),
        "ux": ModuleView(
            "ux",
            CAST["ux"].title,
            CAST["ux"].role,
            Status.PENDING,
            "Revisor UX con screenshots\n" + pending_body,
        ),
        "ui": ModuleView(
            "ui",
            CAST["ui"].title,
            CAST["ui"].role,
            Status.PENDING,
            "Revisor UI con screenshots\n" + pending_body,
        ),
        "code": ModuleView(
            "code", CAST["code"].title, CAST["code"].role, code_status, code_body
        ),
        "approver": ModuleView(
            "approver",
            CAST["approver"].title,
            CAST["approver"].role,
            approver_status,
            "\n".join(approver_lines),
        ),
    }
    if failure is not None:
        for key in ("spec", "builder", "code", "approver"):
            if modules[key].status in {Status.WAITING, Status.RUNNING}:
                modules[key] = ModuleView(
                    key,
                    modules[key].title,
                    modules[key].role,
                    failure,
                    modules[key].body + f"\n\n{stage_label}",
                )

    pr_text = f"  ·  PR #{state.pr_number}" if state.pr_number else ""
    status_bar = (
        f"{project.slug}  ·  {state.session_id}  ·  {stage_label}"
        f"  ·  iter {state.iteration}/{state.max_iterations}{pr_text}  ·  q salir"
    )
    return DashboardView(
        project=project.slug,
        session_id=state.session_id,
        stage=stage_label,
        status_bar=status_bar,
        brain=brain_module,
        modules=modules,
    )
