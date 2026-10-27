from __future__ import annotations

import json
import re
import secrets
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

from dungeory.config import (
    GlobalConfig,
    ProjectConfig,
    dump_global,
    dump_project,
    dump_toml,
    load_project,
)
from dungeory.errors import StoreError
from dungeory.events import Event, append_event, read_events
from dungeory.fs import file_lock, read_json, write_atomic, write_json
from dungeory.schemas import FeatureList, Request, utcnow
from dungeory.state import SessionState, Stage

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SESSION_DIRS = ("specs", "reviews", "ci", "verdicts", "transcripts", "hermes")


class SessionStore:
    def __init__(self, home: Path) -> None:
        self.home = home

    def global_config_path(self) -> Path:
        return self.home / "global" / "global.toml"

    def project_dir(self, slug: str) -> Path:
        return self.home / "projects" / slug

    def project_config_path(self, slug: str) -> Path:
        return self.project_dir(slug) / "project.toml"

    def session_dir(self, project: str, session_id: str) -> Path:
        if not SESSION_ID_RE.match(session_id):
            raise StoreError(f"invalid session id: {session_id!r}")
        return self.project_dir(project) / "sessions" / session_id

    def load_project(self, slug: str) -> ProjectConfig:
        return load_project(self.project_config_path(slug))

    def init_global(self, config: GlobalConfig, *, overwrite: bool = False) -> Path:
        path = self.global_config_path()
        if path.exists() and not overwrite:
            raise StoreError(f"global configuration already exists: {path}")
        write_atomic(path, dump_global(config))
        return path

    def update_project_role(
        self,
        slug: str,
        role: str,
        provider: str,
        model: str,
    ) -> ProjectConfig:
        path = self.project_config_path(slug)
        try:
            with path.open("rb") as handle:
                payload = tomllib.load(handle)
        except FileNotFoundError as exc:
            raise StoreError(f"project not found: {slug}") from exc
        except tomllib.TOMLDecodeError as exc:
            raise StoreError(f"invalid project TOML: {exc}") from exc
        roles = payload.get("roles")
        if roles is None:
            roles = {}
            payload["roles"] = roles
        if not isinstance(roles, dict):
            raise StoreError("project roles must be a table")
        current = roles.get(role)
        next_role = dict(current) if isinstance(current, dict) else {}
        next_role["provider"] = provider
        next_role["model"] = model
        next_role.pop("fallbacks", None)
        roles[role] = next_role
        write_atomic(path, dump_toml(payload))
        return load_project(path)

    def create_project(
        self,
        project: ProjectConfig,
        *,
        overwrite: bool = False,
        include_defaults: bool = True,
    ) -> Path:
        path = self.project_config_path(project.slug)
        if path.exists() and not overwrite:
            raise StoreError(f"project already exists: {project.slug}")
        write_atomic(path, dump_project(project, include_defaults=include_defaults))
        self.project_dir(project.slug).mkdir(parents=True, exist_ok=True)
        return path

    def create_session(
        self,
        project: ProjectConfig,
        request: Request,
        *,
        max_iterations: int,
    ) -> SessionState:
        session_id = self._new_session_id(project.slug)
        directory = self.session_dir(project.slug, session_id)
        for name in SESSION_DIRS:
            (directory / name).mkdir(parents=True, exist_ok=True)
        state = SessionState.new(
            session_id=session_id,
            project=project.slug,
            max_iterations=max_iterations,
        )
        if not request.trusted:
            state.transition(
                Stage.BLOCKED_HUMAN,
                reason="untrusted request awaiting human approval",
            )
        self._write_request(directory / "request.md", request)
        self.save_state(state)
        self.append_event(
            project.slug,
            session_id,
            "session.created",
            {
                "source": request.source,
                "trusted": request.trusted,
                "stage": state.stage.value,
            },
        )
        return state

    def _new_session_id(self, project: str) -> str:
        stamp = utcnow().strftime("%Y%m%d-%H%M%S")
        for _ in range(20):
            candidate = f"{stamp}-{secrets.token_hex(2)}"
            if not (self.project_dir(project) / "sessions" / candidate).exists():
                return candidate
        raise StoreError("could not allocate a session id")

    def _write_request(self, path: Path, request: Request) -> None:
        header = [
            "---",
            f"source: {request.source}",
            f"trusted: {'true' if request.trusted else 'false'}",
            f"author: {json.dumps(request.author)}",
            f"created_at: {request.created_at.isoformat()}",
            "---",
            "",
        ]
        write_atomic(path, "\n".join(header) + request.text.strip() + "\n")

    def state_path(self, project: str, session_id: str) -> Path:
        return self.session_dir(project, session_id) / "state.json"

    def events_path(self, project: str, session_id: str) -> Path:
        return self.session_dir(project, session_id) / "events.jsonl"

    def save_state(self, state: SessionState) -> None:
        path = self.state_path(state.project, state.session_id)
        with file_lock(path.with_name(path.name + ".lock")):
            write_json(path, state)

    def load_state(self, project: str, session_id: str) -> SessionState:
        payload = read_json(self.state_path(project, session_id))
        try:
            return SessionState.model_validate(payload)
        except ValueError as exc:
            raise StoreError(f"invalid session state: {exc}") from exc

    def append_event(
        self,
        project: str,
        session_id: str,
        event_type: str,
        data: dict[str, Any] | None = None,
    ) -> Event:
        return append_event(
            self.events_path(project, session_id),
            session_id=session_id,
            event_type=event_type,
            data=data,
        )

    def read_events(
        self, project: str, session_id: str, *, limit: int | None = None
    ) -> list[Event]:
        return read_events(self.events_path(project, session_id), limit=limit)

    def write_features(self, state: SessionState, features: FeatureList) -> Path:
        path = self.session_dir(state.project, state.session_id) / "features.json"
        write_json(path, features)
        return path

    def load_features(self, project: str, session_id: str) -> FeatureList:
        path = self.session_dir(project, session_id) / "features.json"
        payload = read_json(path)
        try:
            return FeatureList.model_validate(payload)
        except ValueError as exc:
            raise StoreError(f"invalid features file: {exc}") from exc

    def list_sessions(self, project: str) -> list[SessionState]:
        sessions_dir = self.project_dir(project) / "sessions"
        if not sessions_dir.is_dir():
            return []
        states: list[SessionState] = []
        for directory in sorted(sessions_dir.iterdir()):
            if not directory.is_dir() or not SESSION_ID_RE.match(directory.name):
                continue
            try:
                states.append(self.load_state(project, directory.name))
            except StoreError:
                continue
        return states


def session_age(state: SessionState, *, now: datetime | None = None) -> float:
    reference = now or utcnow()
    return (reference - state.created_at).total_seconds()
