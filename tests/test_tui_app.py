from __future__ import annotations

import asyncio

import pytest
from textual.widgets import Input

from dungeory.config import ModelTarget, ProjectConfig
from dungeory.store import SessionStore
from dungeory.tui import DungeoryTUI, ModelPicker
from tests.support import ScriptedRunner, build_reviewing


@pytest.fixture(autouse=True)
def _provider_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "dummy")


def test_tui_renders_all_modules(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    app = DungeoryTUI(store=store, project=sandbox_project, session_id=state.session_id)

    async def run() -> None:
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            assert app.query_one("#brain-panel")
            for key in (
                "entrada",
                "spec",
                "builder",
                "security",
                "ux",
                "ui",
                "code",
                "approver",
            ):
                assert app.query_one(f"#module-{key}")
            assert "st-ok" in app.query_one("#module-builder").classes
            assert "st-pending" in app.query_one("#module-security").classes
            assert str(app.query_one("#title-entrada").render()) == "THE GATEKEEPER"
            assert app.query_one("#gate-top")
            assert app.query_one("#gate-bottom")
            assert "modelo conectado · opencode-go/glm-5.3" in str(
                app.query_one("#gate-model").render()
            )
            assert app.selected_agent == "code"
            assert "Código conectado" in str(app.query_one("#agent-bar").render())

    asyncio.run(run())


def test_tui_focus_agents_and_picker(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    app = DungeoryTUI(store=store, project=sandbox_project, session_id=state.session_id)

    async def run() -> None:
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            app.action_next_module()
            assert app.focused is not None
            app.select_agent("builder")
            await pilot.pause()
            assert app.selected_agent == "builder"
            assert app.current_module == "builder"
            assert getattr(app.focused, "module_key", None) == "builder"
            assert "Builder conectado" in str(app.query_one("#agent-bar").render())
            assert "modelo conectado · opencode-go/deepseek-v4-pro" in str(
                app.query_one("#gate-model").render()
            )

            await pilot.press("shift+tab")
            await pilot.pause()
            assert getattr(app.focused, "module_key", None) == "spec"
            assert app.selected_agent == "spec-writer"
            assert "Spec Writer conectado" in str(app.query_one("#agent-bar").render())
            await pilot.press("tab")
            await pilot.pause()
            assert getattr(app.focused, "module_key", None) == "builder"
            assert app.selected_agent == "builder"

            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ModelPicker)
            picker = app.screen
            assert isinstance(picker, ModelPicker)
            assert len(picker.models) >= 2
            picker.dismiss(ModelTarget(provider="opencode-go", model="deepseek-v4.1-flash"))
            await pilot.pause()
            assert app.project.roles.builder.model == "deepseek-v4.1-flash"
            assert store.load_project("sandbox").roles.builder.model == "deepseek-v4.1-flash"
            assert "Builder conectado" in str(app.query_one("#agent-bar").render())
            assert "opencode-go/deepseek-v4.1-flash" in str(
                app.query_one("#gate-model").render()
            )

    asyncio.run(run())


def test_tui_entry_creates_session(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    app = DungeoryTUI(store=store, project=sandbox_project, session_id=state.session_id)
    before = len(store.list_sessions("sandbox"))

    async def run() -> None:
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            request_input = app.query_one("#request-input", Input)
            request_input.focus()
            request_input.value = "Agrega multiply(a, b) y tests"
            await pilot.press("enter")
            await pilot.pause()
            assert app.session_id != state.session_id
            assert len(store.list_sessions("sandbox")) == before + 1
            assert request_input.value == ""
            assert app.selected_agent == "spec-writer"
            assert "Spec Writer conectado" in str(
                app.query_one("#agent-bar").render()
            )
            loaded = store.load_state("sandbox", app.session_id or "")
            assert loaded.stage.value == "received"

    asyncio.run(run())
