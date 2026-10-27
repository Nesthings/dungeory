from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from dungeory.config import Commands, GlobalConfig, ProjectConfig
from dungeory.schemas import Feature, FeatureList, Request
from dungeory.store import SessionStore


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "dungeory"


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


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    path = tmp_path / "sandbox"
    (path / "brain" / "adr").mkdir(parents=True)
    (path / "sandbox_math").mkdir()
    (path / "tests").mkdir()
    (path / "brain" / "stack.md").write_text(
        "# Stack\n\n- Python 3.12, solo stdlib.\n- Tests con unittest.\n", encoding="utf-8"
    )
    (path / "brain" / "adr" / "0001-stdlib.md").write_text(
        "# ADR 0001\n\n- Estado: accepted\n- Decisión: solo stdlib.\n", encoding="utf-8"
    )
    (path / "sandbox_math" / "__init__.py").write_text(
        "from sandbox_math.core import add\n\n__all__ = [\"add\"]\n", encoding="utf-8"
    )
    (path / "sandbox_math" / "core.py").write_text(
        "def add(left: int, right: int) -> int:\n    return left + right\n", encoding="utf-8"
    )
    (path / "tests" / "test_core.py").write_text(
        "import unittest\n\nfrom sandbox_math import add\n\n\n"
        "class AddTests(unittest.TestCase):\n"
        "    def test_positive(self) -> None:\n"
        "        self.assertEqual(add(2, 3), 5)\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Tests"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "tests@example.com"], cwd=path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=path, check=True)
    return path


@pytest.fixture
def ci_commands() -> Commands:
    code = "import pathlib, sys; sys.exit(0 if pathlib.Path('ok.txt').exists() else 1)"
    return Commands(test=f'{sys.executable} -c "{code}"')


@pytest.fixture
def sandbox_project(store: SessionStore, git_repo: Path, ci_commands: Commands) -> ProjectConfig:
    project = ProjectConfig(slug="sandbox", repo=git_repo, commands=ci_commands)
    store.create_project(project)
    return project
