from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from dungeory.config import GlobalConfig, resolve_settings
from dungeory.errors import StoreError
from dungeory.schemas import FeatureList, Request
from dungeory.state import Stage
from dungeory.store import SESSION_DIRS, SessionStore


def test_create_session_layout(
    store: SessionStore, session: tuple[str, str], request_text: str
) -> None:
    project, session_id = session
    directory = store.session_dir(project, session_id)
    for name in SESSION_DIRS:
        assert (directory / name).is_dir()
    assert (directory / "request.md").is_file()
    assert (directory / "state.json").is_file()
    assert (directory / "events.jsonl").is_file()
    request_md = (directory / "request.md").read_text(encoding="utf-8")
    assert "source: cli" in request_md
    assert request_text in request_md
    state = store.load_state(project, session_id)
    assert state.stage is Stage.RECEIVED
    assert store.read_events(project, session_id)[0].type == "session.created"


def test_untrusted_request_is_blocked(store: SessionStore) -> None:
    state = store.create_session(
        store.load_project("demo"),
        Request(text="issue body", source="github", trusted=False),
        max_iterations=3,
    )
    loaded = store.load_state(state.project, state.session_id)
    assert loaded.stage is Stage.BLOCKED_HUMAN
    assert loaded.blocked_reason is not None


def test_features_roundtrip(
    store: SessionStore, session: tuple[str, str], features: FeatureList
) -> None:
    project, session_id = session
    state = store.load_state(project, session_id)
    path = store.write_features(state, features)
    assert path.is_file()
    loaded = store.load_features(project, session_id)
    assert loaded.ids() == ["F-001", "F-002"]


def test_state_roundtrip(store: SessionStore, session: tuple[str, str]) -> None:
    project, session_id = session
    state = store.load_state(project, session_id)
    state.transition(Stage.SPEC_DRAFTED)
    state.branch = "dungeory/demo/F-001"
    store.save_state(state)
    loaded = store.load_state(project, session_id)
    assert loaded.stage is Stage.SPEC_DRAFTED
    assert loaded.branch == "dungeory/demo/F-001"


def test_events_are_serialized_under_concurrency(
    store: SessionStore, session: tuple[str, str]
) -> None:
    project, session_id = session

    def write(index: int) -> None:
        store.append_event(project, session_id, "test.event", {"index": index})

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, range(40)))
    events = store.read_events(project, session_id)
    test_events = [event for event in events if event.type == "test.event"]
    assert len(test_events) == 40
    assert {event.data["index"] for event in test_events} == set(range(40))


def test_events_limit(store: SessionStore, session: tuple[str, str]) -> None:
    project, session_id = session
    for index in range(5):
        store.append_event(project, session_id, "test.event", {"index": index})
    events = store.read_events(project, session_id, limit=3)
    assert [event.data["index"] for event in events] == [2, 3, 4]


def test_update_project_role_persists_only_that_role(store: SessionStore) -> None:
    updated = store.update_project_role(
        "demo", "builder", "anthropic", "claude-sonnet-4.6"
    )
    assert updated.roles.builder.provider == "anthropic"
    assert updated.roles.builder.model == "claude-sonnet-4.6"
    text = store.project_config_path("demo").read_text(encoding="utf-8")
    assert "[roles.builder]" in text
    settings = resolve_settings(GlobalConfig(), updated)
    assert settings.roles.builder.model == "claude-sonnet-4.6"
    assert settings.roles.code.model == "glm-5.3"


def test_invalid_session_id(store: SessionStore) -> None:
    with pytest.raises(StoreError, match="invalid session id"):
        store.session_dir("demo", "../escape")


def test_missing_state(store: SessionStore, tmp_path: Path) -> None:
    with pytest.raises(StoreError):
        store.load_state("demo", "20260101-000000-abcd")


def test_duplicate_project(store: SessionStore) -> None:
    with pytest.raises(StoreError, match="already exists"):
        store.create_project(store.load_project("demo"))
