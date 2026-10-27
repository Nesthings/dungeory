from __future__ import annotations

import asyncio

from factory.config import ProjectConfig
from factory.store import SessionStore
from factory.tui import FactoryTUI
from tests.support import ScriptedRunner, build_reviewing


def test_tui_renders_all_modules(
    store: SessionStore, sandbox_project: ProjectConfig
) -> None:
    state = build_reviewing(store, sandbox_project, ScriptedRunner())
    app = FactoryTUI(store=store, project=sandbox_project, session_id=state.session_id)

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

    asyncio.run(run())
