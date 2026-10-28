from __future__ import annotations

from dungeory.cast import CAST
from dungeory.config import GlobalConfig, ProjectConfig, resolve_settings
from dungeory.review import Reviewer
from dungeory.state import Stage
from dungeory.store import SessionStore
from dungeory.tui_data import Status, build_dashboard
from tests.support import ReviewRunner, ScriptedRunner, build_reviewing

PASS = (
    '{"role":"code","verdict":"pass","findings":[],"summary":"ok"}'
)


def test_cast_has_all_modules() -> None:
    assert {item.title for item in CAST.values()} == {
        "THE ARCHITECT",
        "THE GATEKEEPER",
        "THE SCRIBE",
        "THE FORGEKEEPER",
        "THE INQUISITOR",
        "THE ORACLE",
        "THE ARTIFICER",
        "THE EXAMINER",
        "THE ARBITER",
    }


def test_dashboard_without_sessions(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    view = build_dashboard(store, sandbox_project)
    assert view.session_id is None
    assert view.stage == "sin sesión"
    assert view.brain.status is Status.OK
    assert "solo stdlib" in view.brain.body
    assert all(module.status is Status.WAITING for module in view.modules.values())


def test_dashboard_after_build(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    view = build_dashboard(store, sandbox_project)
    assert view.session_id == state.session_id
    assert view.modules["entrada"].status is Status.OK
    assert view.modules["spec"].status is Status.OK
    assert view.modules["builder"].status is Status.OK
    assert "F-001" in view.modules["spec"].body
    assert "CI: OK" in view.modules["builder"].body
    assert view.modules["security"].status is Status.PENDING
    assert view.modules["ux"].status is Status.PENDING
    assert view.modules["ui"].status is Status.PENDING
    assert view.modules["code"].status is Status.RUNNING
    assert view.modules["approver"].status is Status.WAITING


def test_dashboard_after_review(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    reviewer = Reviewer(
        store=store,
        project=sandbox_project,
        settings=resolve_settings(GlobalConfig(), sandbox_project),
        runner=ReviewRunner([PASS]),
    )
    reviewed = reviewer.review(state)
    view = build_dashboard(store, sandbox_project, reviewed.session_id)
    assert view.modules["code"].status is Status.OK
    assert "veredicto: pass" in view.modules["code"].body
    assert view.modules["approver"].status is Status.RUNNING
    assert "review: pass" in view.modules["approver"].body
    assert "gate humano: requerido" in view.modules["approver"].body


def test_dashboard_blocked(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    state.transition(Stage.BLOCKED_HUMAN)
    store.save_state(state)
    view = build_dashboard(store, sandbox_project)
    assert view.modules["spec"].status is Status.OK
    assert view.modules["builder"].status is Status.OK
    assert view.modules["code"].status is Status.BLOCKED
    assert view.modules["approver"].status is Status.BLOCKED
