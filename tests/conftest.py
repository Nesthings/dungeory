from __future__ import annotations

from pathlib import Path

import pytest

from factory.config import GlobalConfig, ProjectConfig
from factory.schemas import Feature, FeatureList, Request
from factory.store import SessionStore


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "factory"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    return path


@pytest.fixture
def store(home: Path, repo: Path) -> SessionStore:
    session_store = SessionStore(home)
    session_store.init_global(GlobalConfig())
    session_store.create_project(ProjectConfig(slug="demo", repo=repo))
    return session_store


@pytest.fixture
def request_text() -> str:
    return "Implement a tiny feature."


@pytest.fixture
def session(store: SessionStore, request_text: str) -> tuple[str, str]:
    state = store.create_session(
        store.load_project("demo"),
        Request(text=request_text),
        max_iterations=3,
    )
    return state.project, state.session_id


@pytest.fixture
def features() -> FeatureList:
    return FeatureList(
        features=[
            Feature(
                id="F-001",
                title="Add greeting",
                description="Return a greeting for a name.",
                acceptance_tests=["greet('Ana') == 'Hello, Ana!'"],
                paths=["src/demo/greet.py"],
            ),
            Feature(
                id="F-002",
                title="CLI entrypoint",
                description="Expose the greeting from the command line.",
                acceptance_tests=["demo greet Ana prints Hello, Ana!"],
                paths=["src/demo/__main__.py"],
                depends_on=["F-001"],
            ),
        ]
    )
