from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from dungeory.config import GlobalConfig, ProjectConfig, resolve_settings
from dungeory.pipeline import Pipeline
from dungeory.runners.base import RunRequest
from dungeory.schemas import Feature, FeatureList, Request, RunResult
from dungeory.state import SessionState, Stage
from dungeory.store import SessionStore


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


def make_pipeline(
    store: SessionStore,
    project: ProjectConfig,
    runner: ScriptedRunner,
) -> Pipeline:
    return Pipeline(
        store=store,
        project=project,
        settings=resolve_settings(GlobalConfig(), project),
        runner=runner,
    )


def build_reviewing(
    store: SessionStore,
    project: ProjectConfig,
    runner: ScriptedRunner,
    *,
    max_iterations: int = 2,
    request_text: str = "Agrega subtract(a, b) y sus tests.",
) -> SessionState:
    state = store.create_session(
        project,
        Request(text=request_text),
        max_iterations=max_iterations,
    )
    pipeline = make_pipeline(store, project, runner)
    state = pipeline.run(state)
    state = approve(store, state)
    return pipeline.run(state)


FAKE_GH = """#!/bin/sh
LOG="$0.log"
printf '%s\\n' "$*" >> "$LOG"
case "$1 $2" in
  "pr list")
    if [ -f "$0.exists" ]; then
      printf '%s\\n' '[{"number":7,"url":"https://github.com/acme/demo/pull/7","isDraft":true}]'
    else
      printf '%s\\n' '[]'
    fi
    ;;
  "pr create")
    touch "$0.exists"
    printf '%s\\n' 'https://github.com/acme/demo/pull/7'
    ;;
  "pr view")
    if [ -f "$0.merged" ]; then
      printf '%s\\n' '{"number":7,"url":"https://github.com/acme/demo/pull/7","state":"MERGED","isDraft":false}'
    elif [ -f "$0.closed" ]; then
      printf '%s\\n' '{"number":7,"url":"https://github.com/acme/demo/pull/7","state":"CLOSED","isDraft":false}'
    elif [ -f "$0.ready" ]; then
      printf '%s\\n' '{"number":7,"url":"https://github.com/acme/demo/pull/7","state":"OPEN","isDraft":false}'
    else
      printf '%s\\n' '{"number":7,"url":"https://github.com/acme/demo/pull/7","state":"OPEN","isDraft":true}'
    fi
    ;;
  "pr edit") exit 0 ;;
  "pr ready") touch "$0.ready"; exit 0 ;;
  "pr comment") exit 0 ;;
  "api --method") printf '%s\\n' '{}' ;;
  *) printf '%s\\n' 'unexpected args' >&2; exit 2 ;;
esac
"""


def make_fake_gh(path: Path) -> Path:
    import stat

    path.write_text(FAKE_GH, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class ReviewRunner:
    def __init__(self, responses: list[str], *, exit_code: int = 0) -> None:
        self.responses = responses
        self.exit_code = exit_code
        self.calls: list[RunRequest] = []

    def run(self, request: RunRequest) -> RunResult:
        self.calls.append(request)
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        text = self.responses[index] if self.responses else ""
        return RunResult(
            role=request.role,
            exit_code=self.exit_code,
            duration_s=0.01,
            events=[
                {
                    "type": "result",
                    "exit_code": self.exit_code,
                    "text": text,
                }
            ],
        )
