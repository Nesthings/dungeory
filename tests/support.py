from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from factory.runners.base import RunRequest
from factory.schemas import Feature, FeatureList, RunResult
from factory.state import SessionState, Stage
from factory.store import SessionStore


def default_features() -> FeatureList:
    return FeatureList(
        features=[
            Feature(
                id="F-001",
                title="Add subtract",
                description="Subtract two numbers.",
                acceptance_tests=["subtract(5, 2) == 3", "subtract(2, 5) == -3"],
                paths=["sandbox_math/core.py", "sandbox_math/__init__.py"],
            )
        ]
    )


def write_spec_artifacts(
    cwd: Path,
    features: FeatureList | None = None,
    *,
    with_specs: bool = True,
) -> FeatureList:
    resolved = features or default_features()
    (cwd / "features.json").write_text(resolved.model_dump_json(indent=2), encoding="utf-8")
    specs = cwd / "specs"
    specs.mkdir(exist_ok=True)
    if with_specs:
        for feature in resolved.features:
            (specs / f"{feature.id}.md").write_text(
                f"# {feature.id} {feature.title}\n\n{feature.description}\n\n"
                + "\n".join(f"- {test}" for test in feature.acceptance_tests),
                encoding="utf-8",
            )
    return resolved


def approve(store: SessionStore, state: SessionState) -> SessionState:
    features = store.load_features(state.project, state.session_id)
    state.approved_features = features.ids()
    state.transition(Stage.SPEC_APPROVED)
    store.save_state(state)
    return state


class ScriptedRunner:
    def __init__(
        self,
        *,
        spec_writer: Callable[[RunRequest, int], None] | None = None,
        builder: Callable[[RunRequest, int], int] | None = None,
    ) -> None:
        self.spec_writer = spec_writer
        self.builder = builder
        self.calls: list[RunRequest] = []
        self.spec_calls = 0
        self.builder_calls = 0

    def run(self, request: RunRequest) -> RunResult:
        self.calls.append(request)
        if request.role == "spec-writer":
            self.spec_calls += 1
            if self.spec_writer is not None:
                self.spec_writer(request, self.spec_calls)
            else:
                write_spec_artifacts(request.cwd)
            return RunResult(role=request.role, exit_code=0, duration_s=0.01)
        if request.role == "builder":
            self.builder_calls += 1
            if self.builder is not None:
                exit_code = self.builder(request, self.builder_calls)
            else:
                exit_code = 0
                (request.cwd / "sandbox_math" / "core.py").write_text(
                    "def add(left: int, right: int) -> int:\n"
                    "    return left + right\n\n\n"
                    "def subtract(left: int, right: int) -> int:\n"
                    "    return left - right\n",
                    encoding="utf-8",
                )
                (request.cwd / "ok.txt").write_text("ok\n", encoding="utf-8")
            return RunResult(role=request.role, exit_code=exit_code, duration_s=0.01)
        return RunResult(role=request.role, exit_code=0, duration_s=0.0)
