from __future__ import annotations

import asyncio

import pytest
from textual.widgets import Input

from dungeory.config import ModelTarget, ProjectConfig
from dungeory.store import SessionStore
from dungeory.tui import DungeoryTUI, ModelPicker, ModulePanel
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
            assert str(app.query_one("#title-entrada").render()) == "THE GATEKEEPER"
            assert str(app.query_one("#title-spec").render()) == "THE SCRIBE"
            assert str(app.query_one("#title-builder").render()) == "THE FORGEKEEPER"
            assert str(app.query_one("#title-security").render()) == "THE INQUISITOR"
            assert str(app.query_one("#title-ux").render()) == "THE ORACLE"
            assert str(app.query_one("#title-ui").render()) == "THE ARTIFICER"
            assert str(app.query_one("#title-code").render()) == "THE EXAMINER"
            assert str(app.query_one("#title-approver").render()) == "THE ARBITER"
            assert str(app.query_one("#brain-title").render()) == "THE ARCHITECT"
            assert "OK" in str(app.query_one("#status-builder").render())
            assert "CONSTRUCCIÓN" in str(app.query_one("#status-builder").render())
            assert app.query_one("#module-security CharacterView")
            assert app.query_one("#module-ux CharacterView")
            assert app.query_one("#module-ui CharacterView")
            assert app.query_one("#module-code CharacterView")
            assert app.query_one("#gate-top")
            assert app.query_one("#gate-bottom")
            assert app.query_one("#module-builder Bevel")
            assert app.query_one("#module-builder CharacterView")
            assert app.query_one("#module-code", ModulePanel).active
            assert "hermes · opencode-go/glm-5.3" in str(
                app.query_one("#gate-model").render()
            )
            assert app.selected_agent == "code"
            assert "Código conectado" in str(app.query_one("#status-bar").render())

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
            assert "Builder conectado" in str(app.query_one("#status-bar").render())
            assert "hermes · opencode-go/deepseek-v4-pro" in str(
                app.query_one("#gate-model").render()
            )

            await pilot.press("shift+tab")
            await pilot.pause()
            assert getattr(app.focused, "module_key", None) == "spec"
            assert app.selected_agent == "spec-writer"
            assert "Spec Writer conectado" in str(app.query_one("#status-bar").render())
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
            assert "Builder conectado" in str(app.query_one("#status-bar").render())
            assert "hermes · opencode-go/deepseek-v4.1-flash" in str(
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
                app.query_one("#status-bar").render()
            )
            loaded = store.load_state("sandbox", app.session_id or "")
            assert loaded.stage.value == "received"

    asyncio.run(run())


def test_tui_debug_layout(
    store: SessionStore,
    sandbox_project: ProjectConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    app = DungeoryTUI(store=store, project=sandbox_project, session_id=state.session_id)
    monkeypatch.setenv("DUNGEORY_TUI_DEBUG", "1")

    async def run() -> None:
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            log = app.store.home / "tui-debug.log"
            assert log.is_file()
            lines = [line for line in log.read_text().splitlines() if line]
            assert any("THE ARCHITECT" in line for line in lines)
            assert any("THE EXAMINER" in line for line in lines)

    asyncio.run(run())
