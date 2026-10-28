from __future__ import annotations

import importlib
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Footer, Header, Input, OptionList, Static
from textual.widgets.option_list import Option

from dungeory.bevel import render_frame
from dungeory.cast import cast
from dungeory.characters.panel import caja_ajustada
from dungeory.config import (
    ModelTarget,
    ProjectConfig,
    RolesConfig,
    dungeory_home,
    load_global,
    resolve_settings,
)
from dungeory.credentials import env_names_for, provider_connected
from dungeory.schemas import Request
from dungeory.state import SessionState
from dungeory.store import SessionStore
from dungeory.tui_data import DashboardView, ModuleView, Status, build_dashboard

MAIN_MODULES = ("entrada", "spec", "builder")
REVIEWERS = ("security", "ux", "ui", "code")
STATUS_COLORS = {
    "ok": "#3fb950",
    "running": "#58a6ff",
    "waiting": "#8b949e",
    "blocked": "#f85149",
    "failed": "#f85149",
    "pending": "#d29922",
}

@dataclass(frozen=True)
class AgentOption:
    key: str
    module: str
    label: str
    role: str
    provider: str
    model: str
    backend: str
    connected: bool
    implemented: bool

    @property
    def display(self) -> str:
        suffix = "" if self.implemented else "  · pendiente"
        return (
            f"{self.label}  ·  {self.backend}  ·  "
            f"{self.provider}/{self.model}{suffix}"
        )


AGENT_MODULES = (
    ("gatekeeper", "entrada", "Gatekeeper", "gatekeeper", True),
    ("spec-writer", "spec", "Spec Writer", "spec_writer", True),
    ("builder", "builder", "Builder", "builder", True),
    ("security", "security", "Seguridad", "security", False),
    ("ux", "ux", "UX", "ux", False),
    ("ui", "ui", "UI", "ui", False),
    ("code", "code", "Código", "code", True),
    ("approver", "approver", "Approver", "approver", True),
)
DEFAULT_AGENT = "code"
MODULE_ROLE = {module: role for _key, module, _label, role, _impl in AGENT_MODULES}
MODULE_LABEL = {module: label for _key, module, label, _role, _impl in AGENT_MODULES}


class Bevel(Static):
    def refresh_frame(self) -> None:
        width = max(1, self.size.width)
        height = max(1, self.size.height)
        active = bool(getattr(self.parent, "active", False))
        engraved = width < 24 or height < 8
        self.update(
            render_frame(
                width,
                height,
                active=active,
                engraved=engraved,
            )
        )

    def on_resize(self) -> None:
        self.refresh_frame()


class CharacterView(Static):
    def __init__(self, character_key: str, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self.character_key = character_key
        self.character = importlib.import_module(
            f"dungeory.characters.{cast(character_key).character}"
        )

    def advance(self, t: float) -> None:
        area_w = max(1, self.size.width)
        area_h = max(1, self.size.height)
        if area_w < 4 or area_h < 1:
            self.update("")
            return
        cols, rows = caja_ajustada(area_w, area_h, self.character.COLS, self.character.ROWS)
        lines = self.character.frame(t, cols=cols, rows=rows)
        content = Text.from_ansi("\n".join(lines))
        content.no_wrap = True
        content.overflow = "crop"
        self.update(content)

    def _debug_layout(self) -> None:
        if not os.environ.get("DUNGEORY_TUI_DEBUG"):
            return
        area_w = max(1, self.size.width)
        area_h = max(1, self.size.height)
        cols, rows = caja_ajustada(area_w, area_h, self.character.COLS, self.character.ROWS)
        panel = self.parent
        while panel is not None and not isinstance(panel, ModulePanel):
            panel = panel.parent
        panel_w = panel.size.width if isinstance(panel, ModulePanel) else area_w
        panel_h = panel.size.height if isinstance(panel, ModulePanel) else area_h
        ratio = cols / rows if rows else 0.0
        natural = self.character.COLS / self.character.ROWS
        title = cast(self.character_key).title
        line = (
            f"{title:<16} panel {panel_w}x{panel_h}   área {area_w}x{area_h}   "
            f"personaje {cols}x{rows}   natural {self.character.COLS}x{self.character.ROWS}   "
            f"ratio {ratio:.2f} vs {natural:.2f}"
        )
        store = getattr(self.app, "store", None)
        root = store.home if isinstance(store, SessionStore) else dungeory_home()
        root.mkdir(parents=True, exist_ok=True)
        with (root / "tui-debug.log").open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def on_resize(self) -> None:
        self.advance(time.monotonic())
        self._debug_layout()


class ModulePanel(Container):
    can_focus = True

    def __init__(
        self,
        module_key: str,
        *children: Widget,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(*children, id=id, classes=classes)
        self.module_key = module_key
        self.active = False

    def set_active(self, active: bool) -> None:
        if self.active != active:
            self.active = active
            for bevel in self.query(Bevel):
                bevel.refresh_frame()

    def on_click(self) -> None:
        self.focus()
        handler = getattr(self.app, "module_clicked", None)
        if callable(handler):
            handler(self.module_key)


class ModelPicker(ModalScreen[ModelTarget | None]):
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        ("escape", "cancel", "Cancelar"),
    ]

    def __init__(
        self,
        module_label: str,
        models: list[ModelTarget],
        current: ModelTarget,
        home: Path,
    ) -> None:
        super().__init__()
        self.module_label = module_label
        self.models = models
        self.current = current
        self.home = home

    def compose(self) -> ComposeResult:
        with Container(id="model-dialog"):
            yield Static(
                f"MODELOS · {self.module_label}",
                id="model-title",
            )
            yield Static(
                "Enter para aplicar  ·  Esc para cancelar",
                id="model-help",
            )
            yield OptionList(
                *[
                    Option(
                        ("● " if provider_connected(model.provider, self.home) else "○ ")
                        + f"{model.provider}/{model.model}"
                        + ("  · actual" if model == self.current else ""),
                        id=str(index),
                        disabled=not provider_connected(model.provider, self.home),
                    )
                    for index, model in enumerate(self.models)
                ],
                id="model-options",
            )

    def on_mount(self) -> None:
        options = self.query_one("#model-options", OptionList)
        for index, model in enumerate(self.models):
            if model == self.current:
                options.highlighted = index
                break
        options.focus()

    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        event.stop()
        if event.option.id is None:
            return
        self.dismiss(self.models[int(event.option.id)])

    def action_cancel(self) -> None:
        self.dismiss(None)


class DungeoryTUI(App[None]):
    TITLE = "THE LIVING DUNGEON"
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("tab", "next_module", "Siguiente módulo", priority=True),
        Binding("shift+tab", "prev_module", "Módulo anterior", priority=True),
        Binding("shift+right", "next_module", "", show=False, priority=True),
        Binding("shift+left", "prev_module", "", show=False, priority=True),
        ("enter", "open_model", "Modelo"),
        ("ctrl+n", "focus_request", "Nuevo request"),
        ("r", "refresh", "Refrescar"),
        ("q", "quit", "Salir"),
    ]
    CSS = """
    Screen {
        layout: vertical;
        background: #050706;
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
        border: none;
        background: #050706;
    }
    .bevel {
        position: absolute;
        width: 100%;
        height: 100%;
        background: #050706;
    }
    .module-content {
        margin: 2 2;
        width: 100%;
        height: 100%;
        background: #050706;
    }
    #brain-panel .module-content {
        margin: 2 2;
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
        border: none;
        background: #050706;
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
        margin: 0;
    }
    #reviewers .module-content {
        margin: 1 1;
    }
    .module-title {
        height: 1;
        text-style: bold;
        color: #e6dfc9;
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
    .character {
        height: 12;
        width: 100%;
        background: #050706;
        content-align: center middle;
    }
    #reviewers .character {
        height: 1fr;
    }
    #brain-panel .character {
        height: 4;
    }
    .gate-character {
        height: 1fr;
        background: #050706;
        content-align: center middle;
    }
    #gate-top {
        height: 1fr;
        border: none;
        content-align: center middle;
        background: #050706;
    }
    #gate-ascii {
        width: 100%;
        color: #3fb950;
        text-align: center;
    }
    #gate-bottom {
        height: 8;
        border: none;
        background: #050706;
        padding: 0 1;
        margin-top: 0;
    }
    #gate-model {
        height: 1;
        color: #3fb950;
    }
    .gate-request-label {
        height: 1;
        color: #8b949e;
    }
    #request-input {
        height: 3;
        border: none;
        background: #050706;
        color: #e6edf3;
        padding: 0 1;
    }
    #status-bar {
        height: 1;
        background: #161b22;
        color: #8b949e;
        padding: 0 1;
    }
    #agent-bar {
        height: 1;
        background: #0d1f14;
        color: #3fb950;
        padding: 0 1;
    }
    ModelPicker {
        align: center middle;
        background: #000000 60%;
    }
    #model-dialog {
        width: 64;
        height: auto;
        max-height: 16;
        border: round #58a6ff;
        background: #161b22;
        padding: 1 2;
    }
    #model-title {
        height: 1;
        text-style: bold;
        color: #58a6ff;
    }
    #model-help {
        height: 1;
        color: #8b949e;
        margin-bottom: 1;
    }
    #model-options {
        height: auto;
        max-height: 10;
        background: #11161d;
    }
    """

    def __init__(
        self,
        *,
        store: SessionStore,
        project: ProjectConfig,
        session_id: str | None = None,
        refresh_seconds: float = 2.0,
        agent: str | None = None,
    ) -> None:
        super().__init__()
        self.store = store
        self.project = project
        self.session_id = session_id
        self.refresh_seconds = refresh_seconds
        self.settings = resolve_settings(load_global(store.global_config_path()), project)
        self.agents = self._build_agents()
        self.agents_by_key = {item.key: item for item in self.agents}
        self.module_agent = {item.module: item.key for item in self.agents}
        self.selected_agent = agent if agent in self.agents_by_key else DEFAULT_AGENT
        self.current_module = self.agents_by_key[self.selected_agent].module
        self.sub_title = f"{project.slug}  ·  {session_id or 'última sesión'}"

    def _build_agents(self) -> tuple[AgentOption, ...]:
        agents: list[AgentOption] = []
        for key, module, label, role, implemented in AGENT_MODULES:
            role_model = self.settings.roles.for_role(role)
            agents.append(
                AgentOption(
                    key=key,
                    module=module,
                    label=label,
                    role=role,
                    provider=role_model.provider,
                    model=role_model.model,
                    backend=role_model.backend,
                    connected=provider_connected(role_model.provider, self.store.home),
                    implemented=implemented,
                )
            )
        return tuple(agents)

    def module_block(
        self,
        key: str,
        *,
        extra_class: str = "",
    ) -> ComposeResult:
        classes = f"module {extra_class}".strip()
        with ModulePanel(key, id=f"module-{key}", classes=classes):
            yield Bevel(classes="bevel")
            with Container(classes="module-content"):
                yield Static(
                    cast(key).title, id=f"title-{key}", classes="module-title"
                )
                if extra_class == "reviewer":
                    yield CharacterView(key, classes="character")
                else:
                    yield Static("…", id=f"status-{key}", classes="module-status")
                    with VerticalScroll(
                        classes="module-body-scroll", can_focus=False
                    ):
                        yield Static(
                            "Cargando…", id=f"body-{key}", classes="module-body"
                        )
                    yield CharacterView(key, classes="character")

    def gatekeeper_block(self) -> ComposeResult:
        with ModulePanel("entrada", id="module-entrada", classes="module gatekeeper"):
            yield Bevel(classes="bevel")
            with Container(classes="module-content"):
                yield Static(
                    cast("entrada").title,
                    id="title-entrada",
                    classes="module-title",
                )
                yield Static("…", id="status-entrada", classes="module-status")
                with Container(id="gate-top"):
                    yield CharacterView("entrada", id="gate-ascii", classes="gate-character")
                with Container(id="gate-bottom"):
                    yield Static("", id="gate-model")
                    yield Static("REQUEST", classes="gate-request-label")
                    yield Input(
                        placeholder="Escribe el request y pulsa Enter…",
                        id="request-input",
                    )

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with ModulePanel("brain", id="brain-panel"):
            yield Bevel(classes="bevel")
            with Container(classes="module-content"):
                yield Static(cast("brain").title, id="brain-title")
                yield Static("…", id="status-brain", classes="module-status")
                with VerticalScroll(id="brain-scroll", can_focus=False):
                    yield Static("Cargando Brain…", id="brain-body")
                yield CharacterView("brain", classes="character brain-character")
        with Horizontal(id="flow"):
            for key in MAIN_MODULES:
                if key == "entrada":
                    yield from self.gatekeeper_block()
                else:
                    yield from self.module_block(key)
            with Vertical(id="reviewers"):
                for key in REVIEWERS:
                    yield from self.module_block(key, extra_class="reviewer")
            yield from self.module_block("approver")
        yield Static("Cargando sesión…", id="status-bar")
        yield Static("", id="agent-bar")
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_view()
        self._update_agent_bar()
        self._update_gate_model()
        current = self.agents_by_key[self.selected_agent].module
        self.call_after_refresh(self._activate_module, current)
        self.set_interval(self.refresh_seconds, self.refresh_view)
        self.set_interval(0.12, self._animate_characters)

    def _set_active_panel(self, key: str) -> None:
        for panel in self._panels():
            panel.set_active(panel.module_key == key)

    def _panel(self, key: str) -> ModulePanel:
        container_id = "brain-panel" if key == "brain" else f"module-{key}"
        return self.query_one(f"#{container_id}", ModulePanel)

    def _focus_panel(self, key: str) -> None:
        try:
            self._panel(key).focus()
        except Exception:
            return

    def _activate_module(self, key: str) -> None:
        self._set_active_panel(key)
        self._focus_panel(key)

    def _panels(self) -> list[ModulePanel]:
        return list(self.query(ModulePanel))

    def action_next_module(self) -> None:
        panels = self._panels()
        if not panels:
            return
        current = self.focused
        index = panels.index(current) if current in panels else -1
        target = panels[(index + 1) % len(panels)]
        target.focus()
        self.module_focused(target.module_key)

    def action_prev_module(self) -> None:
        panels = self._panels()
        if not panels:
            return
        current = self.focused
        index = panels.index(current) if current in panels else 0
        target = panels[(index - 1) % len(panels)]
        target.focus()
        self.module_focused(target.module_key)

    def module_clicked(self, key: str) -> None:
        if key == "entrada":
            self.module_focused("entrada")
            self.query_one("#request-input", Input).focus()
            return
        agent_key = self.module_agent.get(key)
        if agent_key is not None:
            self.select_agent(agent_key)
        else:
            self._focus_panel(key)
            self.module_focused(key)

    def module_focused(self, key: str) -> None:
        self.current_module = key
        self._set_active_panel(key)
        agent_key = self.module_agent.get(key)
        if agent_key is None:
            return
        if agent_key != self.selected_agent:
            self.selected_agent = agent_key
        self._update_agent_bar()
        self._update_gate_model()

    def select_agent(self, key: str) -> None:
        agent = self.agents_by_key.get(key)
        if agent is None:
            return
        self.selected_agent = key
        self.current_module = agent.module
        self._set_active_panel(agent.module)
        self._focus_panel(agent.module)
        self._update_agent_bar()
        self._update_gate_model()

    def _model_catalog(self) -> list[ModelTarget]:
        targets: list[ModelTarget] = []
        for name in RolesConfig.model_fields:
            role_model = self.settings.roles.for_role(name)
            if role_model.provider == "deterministic":
                continue
            for target in role_model.targets():
                if target not in targets:
                    targets.append(target)
        current = ModelTarget(
            provider=self.agents_by_key[self.selected_agent].provider,
            model=self.agents_by_key[self.selected_agent].model,
        )
        targets.sort(
            key=lambda target: (
                target != current,
                target.provider,
                target.model,
            )
        )
        return targets

    def action_open_model(self) -> None:
        if isinstance(self.focused, Input):
            return
        role = MODULE_ROLE.get(self.current_module)
        agent_key = self.module_agent.get(self.current_module)
        if role is None or agent_key is None:
            self.notify("Este módulo no tiene modelo configurable", severity="warning")
            return
        if role == "approver" or self.agents_by_key[agent_key].provider == "deterministic":
            self.notify("El Approver es determinista: no usa modelo", severity="warning")
            return
        agent = self.agents_by_key[agent_key]
        current = ModelTarget(provider=agent.provider, model=agent.model)
        self.push_screen(
            ModelPicker(
                MODULE_LABEL.get(self.current_module, self.current_module),
                self._model_catalog(),
                current,
                self.store.home,
            ),
            self._model_chosen,
        )

    def _model_chosen(self, result: ModelTarget | None) -> None:
        if result is None:
            return
        role = MODULE_ROLE.get(self.current_module)
        if role is None:
            return
        try:
            self.project = self.store.update_project_role(
                self.project.slug,
                role,
                result.provider,
                result.model,
            )
        except Exception as exc:
            self.notify(f"No se pudo guardar el modelo: {exc}", severity="error", timeout=6)
            return
        self.settings = resolve_settings(
            load_global(self.store.global_config_path()),
            self.project,
        )
        self.agents = self._build_agents()
        self.agents_by_key = {item.key: item for item in self.agents}
        self.module_agent = {item.module: item.key for item in self.agents}
        agent_key = self.module_agent.get(self.current_module, DEFAULT_AGENT)
        self.selected_agent = agent_key
        self._update_agent_bar()
        self._update_gate_model()
        self.refresh_view()
        self.notify(
            f"{MODULE_LABEL.get(self.current_module, self.current_module)} → "
            f"{result.provider}/{result.model}",
            timeout=4,
        )

    def _update_agent_bar(self) -> None:
        agent = self.agents_by_key[self.selected_agent]
        text = Text()
        if agent.connected:
            text.append("● ", style="bold #3fb950")
            text.append(
                f"{agent.label} conectado  ·  {agent.backend}  ·  "
                f"{agent.provider}/{agent.model}",
                style="bold #3fb950",
            )
        else:
            text.append("○ ", style="bold #d29922")
            text.append(
                f"{agent.label} sin conexión  ·  {agent.backend}  ·  "
                f"{agent.provider}/{agent.model}",
                style="bold #d29922",
            )
        if not agent.implemented:
            text.append("  (pendiente)", style="#d29922")
        text.append(
            "   Enter modelos  ·  Shift+Tab módulos  ·  Ctrl+N request  ·  r refrescar  ·  q salir",
            style="#8b949e",
        )
        try:
            self.query_one("#agent-bar", Static).update(text)
        except Exception:
            return

    def action_focus_request(self) -> None:
        self.module_focused("entrada")
        self.query_one("#request-input", Input).focus()

    def create_request(self, text: str) -> SessionState | None:
        value = text.strip()
        if not value:
            self.notify("El request está vacío", severity="warning")
            return None
        state = self.store.create_session(
            self.project,
            Request(text=value),
            max_iterations=self.settings.limits.max_iterations,
        )
        self.session_id = state.session_id
        self.select_agent("spec-writer")
        self.refresh_view()
        self.notify(f"Sesión {state.session_id} creada", timeout=4)
        return state

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "request-input":
            return
        text = event.value
        event.input.value = ""
        try:
            self.create_request(text)
        except Exception as exc:
            self.notify(f"No se pudo crear la sesión: {exc}", severity="error", timeout=6)

    def _update_gate_model(self) -> None:
        try:
            widget = self.query_one("#gate-model", Static)
        except Exception:
            return
        agent = self.agents_by_key[self.selected_agent]
        text = Text()
        if agent.connected:
            text.append("● ", style="bold #3fb950")
            text.append(
                f"modelo conectado · {agent.backend} · "
                f"{agent.provider}/{agent.model}",
                style="bold #3fb950",
            )
        else:
            text.append("○ ", style="bold #d29922")
            names = env_names_for(agent.provider)
            hint = names[0] if names else "credencial"
            text.append(
                f"modelo sin conexión · {agent.backend} · "
                f"{agent.provider}/{agent.model}  (falta {hint})",
                style="bold #d29922",
            )
        widget.update(text)

    def _animate_characters(self) -> None:
        t = time.monotonic()
        for view in self.query(CharacterView):
            view.advance(t)

    def action_refresh(self) -> None:
        self.refresh_view()

    def _status_line(self, module: ModuleView) -> Text:
        accent = STATUS_COLORS.get(module.status.value, "#8b949e")
        if module.status is Status.RUNNING:
            accent = cast(module.key).accent
        status_text = Text()
        status_text.append(module.status.value.upper(), style=f"bold {accent}")
        status_text.append(f" · {module.role}", style="#8b949e")
        return status_text

    def _set_module(self, module: ModuleView) -> None:
        self.query_one(f"#title-{module.key}", Static).update(Text(module.title))
        statuses = self.query(f"#status-{module.key}")
        if statuses:
            statuses.first(Static).update(self._status_line(module))
        bodies = self.query(f"#body-{module.key}")
        if bodies:
            bodies.first(Static).update(Text(module.body))

    def update_view(self, view: DashboardView) -> None:
        self.query_one("#brain-title", Static).update(Text(view.brain.title))
        self.query_one("#status-brain", Static).update(self._status_line(view.brain))
        self.query_one("#brain-body", Static).update(Text(view.brain.body))
        for module in view.modules.values():
            self._set_module(module)
        self.query_one("#status-bar", Static).update(Text(view.status_bar))
        self._update_agent_bar()
        self._update_gate_model()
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
