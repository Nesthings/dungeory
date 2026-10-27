from __future__ import annotations

from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.widgets import Footer, Header, Static

from factory.config import ProjectConfig
from factory.store import SessionStore
from factory.tui_data import DashboardView, ModuleView, build_dashboard

STATUS_CLASSES = (
    "st-ok",
    "st-running",
    "st-waiting",
    "st-blocked",
    "st-failed",
    "st-pending",
)
MAIN_MODULES = (
    ("entrada", "ENTRADA"),
    ("spec", "SPEC WRITER"),
    ("builder", "BUILDER"),
)
REVIEWERS = (
    ("security", "SEGURIDAD"),
    ("ux", "UX"),
    ("ui", "UI"),
    ("code", "CÓDIGO"),
)


class FactoryTUI(App[None]):
    TITLE = "Software Factory"
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        ("r", "refresh", "Refrescar"),
        ("q", "quit", "Salir"),
    ]
    CSS = """
    Screen {
        layout: vertical;
        background: #0d1117;
        color: #e6edf3;
    }
    Header {
        background: #161b22;
        color: #e6edf3;
    }
    Footer {
        background: #161b22;
        color: #8b949e;
    }
    #brain-panel {
        height: 12;
        width: 100%;
        border: round #3fb950;
        background: #11161d;
        padding: 0 1;
    }
    #brain-title {
        height: 1;
        text-style: bold;
        color: #3fb950;
    }
    #brain-scroll {
        height: 1fr;
    }
    #brain-body {
        width: 100%;
    }
    #flow {
        height: 1fr;
        width: 100%;
    }
    .module {
        width: 1fr;
        height: 1fr;
        border: round #30363d;
        background: #11161d;
        padding: 0 1;
        margin: 0 1;
    }
    #reviewers {
        width: 1fr;
        height: 1fr;
        layout: vertical;
        margin: 0 1;
    }
    #reviewers .module {
        width: 100%;
        height: 1fr;
        margin: 0 0 1 0;
        padding: 0 1;
    }
    .module-title {
        height: 1;
        text-style: bold;
        color: #58a6ff;
    }
    .module-status {
        height: 1;
    }
    .module-body-scroll {
        height: 1fr;
    }
    .module-body {
        width: 100%;
    }
    #status-bar {
        height: 1;
        background: #161b22;
        color: #8b949e;
        padding: 0 1;
    }
    .st-ok { border: round #3fb950; }
    .st-running { border: round #58a6ff; }
    .st-waiting { border: round #8b949e; }
    .st-blocked { border: round #f85149; }
    .st-failed { border: round #f85149; }
    .st-pending { border: round #d29922; }
    """

    def __init__(
        self,
        *,
        store: SessionStore,
        project: ProjectConfig,
        session_id: str | None = None,
        refresh_seconds: float = 2.0,
    ) -> None:
        super().__init__()
        self.store = store
        self.project = project
        self.session_id = session_id
        self.refresh_seconds = refresh_seconds
        self.sub_title = f"{project.slug}  ·  {session_id or 'última sesión'}"

    def module_block(
        self,
        key: str,
        title: str,
        *,
        extra_class: str = "",
    ) -> ComposeResult:
        classes = f"module {extra_class}".strip()
        with Container(id=f"module-{key}", classes=classes):
            yield Static(title, id=f"title-{key}", classes="module-title")
            yield Static("…", id=f"status-{key}", classes="module-status")
            with VerticalScroll(classes="module-body-scroll"):
                yield Static("Cargando…", id=f"body-{key}", classes="module-body")

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Container(id="brain-panel"):
            yield Static("BRAIN", id="brain-title")
            with VerticalScroll(id="brain-scroll"):
                yield Static("Cargando Brain…", id="brain-body")
        with Horizontal(id="flow"):
            for key, title in MAIN_MODULES:
                yield from self.module_block(key, title)
            with Vertical(id="reviewers"):
                for key, title in REVIEWERS:
                    yield from self.module_block(key, title, extra_class="reviewer")
            yield from self.module_block("approver", "APPROVER")
        yield Static("Cargando sesión…", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_view()
        self.set_interval(self.refresh_seconds, self.refresh_view)

    def action_refresh(self) -> None:
        self.refresh_view()

    def _set_module(self, module: ModuleView) -> None:
        container = self.query_one(f"#module-{module.key}", Container)
        for status_class in STATUS_CLASSES:
            container.remove_class(status_class)
        container.add_class(f"st-{module.status.value}")
        self.query_one(f"#title-{module.key}", Static).update(Text(module.title))
        self.query_one(f"#status-{module.key}", Static).update(
            Text(module.status.value.upper())
        )
        self.query_one(f"#body-{module.key}", Static).update(Text(module.body))

    def update_view(self, view: DashboardView) -> None:
        self.query_one("#brain-body", Static).update(Text(view.brain.body))
        brain_panel = self.query_one("#brain-panel", Container)
        for status_class in STATUS_CLASSES:
            brain_panel.remove_class(status_class)
        brain_panel.add_class(f"st-{view.brain.status.value}")
        for module in view.modules.values():
            self._set_module(module)
        self.query_one("#status-bar", Static).update(Text(view.status_bar))
        self.sub_title = f"{view.project}  ·  {view.session_id or 'sin sesión'}"

    def refresh_view(self) -> None:
        try:
            view = build_dashboard(self.store, self.project, self.session_id)
        except Exception as exc:  # keep the dashboard alive on bad session data
            self.query_one("#status-bar", Static).update(Text(f"Error: {exc}"))
            return
        if self.session_id is None and view.session_id is not None:
            self.session_id = view.session_id
        self.update_view(view)