from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from factory.config import (
    GlobalConfig,
    ProjectConfig,
    ResolvedSettings,
    factory_home,
    load_global,
    resolve_settings,
)
from factory.errors import FactoryError, StoreError
from factory.github import GhClient
from factory.pipeline import Pipeline
from factory.publish import Publisher
from factory.review import PRSync, Reviewer
from factory.runners.hermes import HermesRunner, load_provider_key
from factory.schemas import Request
from factory.state import SessionState, Stage
from factory.store import SessionStore


def _store(args: argparse.Namespace) -> SessionStore:
    home = Path(args.home).expanduser().resolve() if args.home else factory_home()
    return SessionStore(home)


def _print(payload: Any) -> None:
    if hasattr(payload, "model_dump"):
        print(json.dumps(payload.model_dump(mode="json"), indent=2, sort_keys=True))
    else:
        print(json.dumps(payload, indent=2, sort_keys=True))


def _load_project(store: SessionStore, slug: str) -> tuple[ProjectConfig, ResolvedSettings]:
    project = store.load_project(slug)
    settings = resolve_settings(load_global(store.global_config_path()), project)
    return project, settings


def _load_state(store: SessionStore, args: argparse.Namespace) -> SessionState:
    return store.load_state(args.project, args.session)


def cmd_init(args: argparse.Namespace) -> int:
    store = _store(args)
    path = store.init_global(GlobalConfig(), overwrite=args.force)
    _print({"global_config": str(path)})
    return 0


def cmd_project_init(args: argparse.Namespace) -> int:
    store = _store(args)
    repo = Path(args.repo).expanduser().resolve()
    if not repo.is_dir():
        raise FactoryError(f"repository path does not exist: {repo}")
    project = ProjectConfig(
        slug=args.slug,
        repo=repo,
        base_branch=args.base_branch,
        github=args.github,
    )
    path = store.create_project(project, overwrite=args.force, include_defaults=False)
    _print({"project": project.slug, "config": str(path)})
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    store = _store(args)
    project, settings = _load_project(store, args.project)
    if bool(args.request) == bool(args.request_file):
        raise FactoryError("provide exactly one of --request or --request-file")
    if args.request_file:
        text = Path(args.request_file).expanduser().read_text(encoding="utf-8")
    else:
        text = args.request
    if not text.strip():
        raise FactoryError("request must not be empty")
    trusted = args.source == "cli" and not args.untrusted
    if args.trusted:
        trusted = True
    request = Request(
        text=text,
        source=args.source,
        trusted=trusted,
        author=args.author,
    )
    state = store.create_session(
        project,
        request,
        max_iterations=settings.limits.max_iterations,
    )
    _print(state)
    return 0


def _make_runner(
    store: SessionStore,
    state: SessionState,
) -> HermesRunner:
    session_dir = store.session_dir(state.project, state.session_id)
    return HermesRunner(
        profile_root=session_dir / "hermes",
        api_key=load_provider_key(store.home),
        transcript_root=session_dir / "transcripts",
    )


def cmd_run(args: argparse.Namespace) -> int:
    store = _store(args)
    project, settings = _load_project(store, args.project)
    state = _load_state(store, args)
    runner = _make_runner(store, state)
    pipeline = Pipeline(
        store=store,
        project=project,
        settings=settings,
        runner=runner,
    )
    state = pipeline.run(state)
    _print(state)
    return 0


def _make_gh_client(project: ProjectConfig) -> GhClient:
    return GhClient(repo=project.github, cwd=project.repo)


def cmd_publish(args: argparse.Namespace) -> int:
    store = _store(args)
    project, settings = _load_project(store, args.project)
    state = _load_state(store, args)
    publisher = Publisher(
        store=store,
        project=project,
        settings=settings,
        gh=_make_gh_client(project),
    )
    state = publisher.publish(state)
    _print(state)
    return 0


def cmd_tui(args: argparse.Namespace) -> int:
    from factory.tui import FactoryTUI

    store = _store(args)
    project, _settings = _load_project(store, args.project)
    app = FactoryTUI(
        store=store,
        project=project,
        session_id=args.session,
        refresh_seconds=args.refresh,
    )
    app.run()
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    store = _store(args)
    project, settings = _load_project(store, args.project)
    state = _load_state(store, args)
    reviewer = Reviewer(
        store=store,
        project=project,
        settings=settings,
        runner=_make_runner(store, state),
        gh=_make_gh_client(project),
    )
    state = reviewer.review(state)
    _print(state)
    return 0


def cmd_sync_pr(args: argparse.Namespace) -> int:
    store = _store(args)
    project, _settings = _load_project(store, args.project)
    state = _load_state(store, args)
    sync = PRSync(store=store, gh=_make_gh_client(project))
    state = sync.sync(state)
    _print(state)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    store = _store(args)
    state = _load_state(store, args)
    events = store.read_events(args.project, args.session, limit=args.limit)
    _print(
        {
            "state": state.model_dump(mode="json"),
            "session_dir": str(store.session_dir(args.project, args.session)),
            "events": [event.model_dump(mode="json") for event in events],
        }
    )
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    store = _store(args)
    state = _load_state(store, args)
    if state.stage is not Stage.SPEC_DRAFTED:
        raise FactoryError(f"cannot approve features in stage {state.stage.value}")
    features = store.load_features(args.project, args.session)
    state.approved_features = features.ids()
    state.transition(Stage.SPEC_APPROVED)
    store.save_state(state)
    store.append_event(
        args.project,
        args.session,
        "spec.approved",
        {"features": state.approved_features, "iteration": state.iteration},
    )
    _print(state)
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    store = _store(args)
    state = _load_state(store, args)
    target = Stage(args.stage)
    state.resume_to(target)
    store.save_state(state)
    store.append_event(
        args.project,
        args.session,
        "session.resumed",
        {"stage": target.value, "reason": args.reason},
    )
    _print(state)
    return 0


def cmd_logs(args: argparse.Namespace) -> int:
    store = _store(args)
    events = store.read_events(args.project, args.session, limit=args.limit)
    for event in events:
        print(event.model_dump_json())
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    store = _store(args)
    states = store.list_sessions(args.project)
    if args.json:
        _print([state.model_dump(mode="json") for state in states])
        return 0
    if not states:
        print("no sessions")
        return 0
    for state in states:
        print(
            f"{state.session_id}  {state.stage.value:<14} "
            f"iter={state.iteration}  updated={state.updated_at.isoformat()}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="factoryctl")
    parser.add_argument("--home", help="factory home (default: $FACTORY_HOME or ~/.factory)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="write the default global configuration")
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=cmd_init)

    project = subparsers.add_parser("project", help="manage projects")
    project_sub = project.add_subparsers(dest="project_command", required=True)
    project_init = project_sub.add_parser("init", help="register a project")
    project_init.add_argument("--slug", required=True)
    project_init.add_argument("--repo", required=True)
    project_init.add_argument("--base-branch", default="main")
    project_init.add_argument("--github", default=None)
    project_init.add_argument("--force", action="store_true")
    project_init.set_defaults(func=cmd_project_init)

    new = subparsers.add_parser("new", help="create a session from a request")
    new.add_argument("--project", required=True)
    new.add_argument("--request")
    new.add_argument("--request-file")
    new.add_argument(
        "--source",
        choices=("cli", "telegram", "github", "sentry"),
        default="cli",
    )
    new.add_argument("--author", default=None)
    new.add_argument("--trusted", action="store_true")
    new.add_argument("--untrusted", action="store_true")
    new.set_defaults(func=cmd_new)

    run = subparsers.add_parser("run", help="advance the session with the next pipeline stage")
    run.add_argument("--project", required=True)
    run.add_argument("--session", required=True)
    run.set_defaults(func=cmd_run)

    publish = subparsers.add_parser(
        "publish",
        help="rebase, rerun CI, push the branch and open/update a draft PR",
    )
    publish.add_argument("--project", required=True)
    publish.add_argument("--session", required=True)
    publish.set_defaults(func=cmd_publish)

    tui = subparsers.add_parser("tui", help="open the read-only factory dashboard")
    tui.add_argument("--project", required=True)
    tui.add_argument("--session", default=None)
    tui.add_argument("--refresh", type=float, default=2.0)
    tui.set_defaults(func=cmd_tui)

    review = subparsers.add_parser(
        "review",
        help="run the code reviewer and update the PR/verdict",
    )
    review.add_argument("--project", required=True)
    review.add_argument("--session", required=True)
    review.set_defaults(func=cmd_review)

    sync_pr = subparsers.add_parser(
        "sync-pr",
        help="refresh PR state and mark the session done when merged",
    )
    sync_pr.add_argument("--project", required=True)
    sync_pr.add_argument("--session", required=True)
    sync_pr.set_defaults(func=cmd_sync_pr)

    status = subparsers.add_parser("status", help="show session state and recent events")
    status.add_argument("--project", required=True)
    status.add_argument("--session", required=True)
    status.add_argument("--limit", type=int, default=20)
    status.set_defaults(func=cmd_status)

    approve = subparsers.add_parser("approve", help="approve the feature list")
    approve.add_argument("--project", required=True)
    approve.add_argument("--session", required=True)
    approve.set_defaults(func=cmd_approve)

    resume = subparsers.add_parser("resume", help="resume a blocked or interrupted session")
    resume.add_argument("--project", required=True)
    resume.add_argument("--session", required=True)
    resume.add_argument("--stage", required=True, choices=[stage.value for stage in Stage])
    resume.add_argument("--reason", default=None)
    resume.set_defaults(func=cmd_resume)

    logs = subparsers.add_parser("logs", help="print session events as JSONL")
    logs.add_argument("--project", required=True)
    logs.add_argument("--session", required=True)
    logs.add_argument("--limit", type=int, default=None)
    logs.set_defaults(func=cmd_logs)

    listing = subparsers.add_parser("list", help="list project sessions")
    listing.add_argument("--project", required=True)
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FactoryError, StoreError, ValidationError, OSError) as exc:
        print(f"factoryctl: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
