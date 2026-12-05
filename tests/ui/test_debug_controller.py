"""Debug → Start (F5) end to end with fake cargo, probe-rs and its DAP server: the build, the
chip check, the session, the toolbar, the Debug tab, the breakpoints and sharing the probe."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from nightexpress.controllers.build_controller import BuildController
from nightexpress.controllers.debug_controller import DebugController
from nightexpress.controllers.upload_controller import UploadController
from nightexpress.models.entities import (
    DebugState,
    MemoryUsage,
    OperationState,
    ProbeInfo,
    ProjectConfig,
    UploadMethod,
)
from nightexpress.models.state import (
    BuildModel,
    DebugModel,
    PortsModel,
    ProjectModel,
    Screen,
    UploadModel,
)
from nightexpress.services.board_catalog import BoardCatalog
from nightexpress.services.cargo_service import CargoService
from nightexpress.services.dap_client import DapClient
from nightexpress.services.debug_session import DebugSession
from nightexpress.services.probe_rs import ProbeRsService
from nightexpress.views.bottom_panel_view import DEBUG_TAB
from nightexpress.views.main_window import MainWindow

pytestmark = pytest.mark.ui

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
FAKE_CARGO = str(FIXTURES / "fake_cargo.py")
FAKE_PROBE_RS = str(FIXTURES / "fake_probe_rs.py")
CATALOG = BoardCatalog.load()
STLINK = ProbeInfo("STLink V2", 0x0483, 0x3748, "2C3B15157416303030303032")


class Env:
    def __init__(self, qtbot, dispose, tmp_path: Path, monkeypatch, settings_store) -> None:
        self.qtbot = qtbot
        self.window = MainWindow("NightExpress", "0.1.0")
        dispose(self.window)
        self.errors: list[tuple[str, str]] = []
        self.window.show_error = lambda title, text: self.errors.append((title, text))
        self.project_dir = tmp_path / "blinky"
        self.main = self.project_dir / "src" / "main.rs"
        self.main.parent.mkdir(parents=True)
        self.main.write_text("\n".join(f"// line {n}" for n in range(1, 40)) + "\n")
        monkeypatch.setenv("FAKE_DAP_SOURCE", str(self.main))
        self.probe_scenario = "one"
        self.project = ProjectModel()
        self.build = BuildModel()
        self.upload = UploadModel()
        self.ports = PortsModel()
        self.model = DebugModel()
        self.settings = settings_store
        self.builds = BuildController(
            self.window,
            self.project,
            self.build,
            CATALOG,
            CargoService(parent=self.window),
            lambda: (sys.executable, FAKE_CARGO, "success"),
            save_all=lambda: True,
            open_file=lambda _p: True,
            read_memory=lambda *_a: MemoryUsage(1064, 32768, 4, 10240),
        )
        self.probe_rs = ProbeRsService(parent=self.window)
        self.session = DebugSession(DapClient(parent=self.window), parent=self.window)
        self.controller = DebugController(
            self.window,
            self.project,
            self.model,
            self.ports,
            CATALOG,
            self.builds,
            self.probe_rs,
            self.session,
            self.probe_command,
            settings=settings_store,
            is_busy=lambda: self.builds.is_busy or self.uploads.is_busy,
        )
        self.uploads = UploadController(
            self.window,
            self.project,
            self.upload,
            self.ports,
            CATALOG,
            self.builds,
            self.probe_rs,
            self.probe_command,
            install_hint="brew install probe-rs-tools",
            probe_user=self.controller,
        )
        self.window.set_project("blinky", self.project_dir)
        self.project.open_project(
            ProjectConfig(self.project_dir, "blinky", "stm32f103c6-minimal", UploadMethod.PROBE_RS)
        )
        self.ports.set_targets([STLINK])
        self.ports.select(STLINK.stable_id)

    def probe_command(self) -> tuple[str, ...]:
        return (sys.executable, FAKE_PROBE_RS, self.probe_scenario)

    def press(self, command: str) -> None:
        self.window.debug_command.emit(command)

    def wait_state(self, state: DebugState, timeout: int = 30_000) -> None:
        self.qtbot.waitUntil(lambda: self.model.state is state, timeout=timeout)


@pytest.fixture
def env(qtbot, dispose, tmp_path, monkeypatch, settings_store) -> Env:
    environment = Env(qtbot, dispose, tmp_path, monkeypatch, settings_store)
    yield environment
    environment.session.kill()


def test_f5_builds_flashes_and_stops_at_the_breakpoint(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    states: list[DebugState] = []
    env.model.state_changed.connect(states.append)
    env.press("debug_start")
    env.wait_state(DebugState.STOPPED)
    assert states[:3] == [DebugState.BUILDING, DebugState.STARTING, DebugState.RUNNING]
    stop = env.model.stop
    assert stop is not None and stop.top.path == env.main and stop.top.line == 23

    # What the user sees: the Debug tab with the stack, the session's buttons, the place.
    assert env.window.bottom_panel.tabs.currentIndex() == DEBUG_TAB
    panel = env.window.debug_panel
    assert panel.stack.item(0).text() == "main — main.rs:23"
    env.qtbot.waitUntil(lambda: panel.variables.topLevelItem(0).childCount() == 2)
    assert panel.variables.topLevelItem(0).child(0).text(0) == "led"
    toolbar = env.window.toolbar
    assert not toolbar.debug_controls.isHidden()  # instead of the build buttons
    assert toolbar.upload_button.isHidden()
    assert env.window.actions_by_name["step_over"].isEnabled()
    assert not env.window.actions_by_name["upload"].isEnabled()
    assert "main.rs:23" in env.window.status_bar.activity_status.text()

    env.press("step_over")
    env.qtbot.waitUntil(lambda: env.model.stop is not None and env.model.stop.top.line == 24)
    env.press("debug_stop")
    env.wait_state(DebugState.IDLE)
    assert not env.session.is_active
    assert toolbar.debug_controls.isHidden() and not toolbar.upload_button.isHidden()
    assert env.window.actions_by_name["upload"].isEnabled()


def test_opening_a_variable_asks_for_its_members(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.press("debug_start")
    env.wait_state(DebugState.STOPPED)
    locals_ = env.window.debug_panel.variables.topLevelItem(0)
    env.qtbot.waitUntil(lambda: locals_.childCount() == 2)
    led = locals_.child(0)
    led.setExpanded(True)
    env.qtbot.waitUntil(lambda: led.childCount() == 1)
    assert (led.child(0).text(0), led.child(0).text(1)) == ("pin", "PC13")


def test_debugging_needs_an_st_link(env: Env) -> None:
    env.ports.set_targets([])  # nothing connected (with one, the device menu would open)
    toasts = env.window.toasts
    env.press("debug_start")
    assert env.model.state is DebugState.IDLE and not env.builds.is_busy
    assert toasts.toasts and "ST-Link" in toasts.toasts[-1].title_text


def test_a_build_that_fails_at_once_ends_the_start(env: Env) -> None:
    shutil.rmtree(env.project_dir)  # cargo cannot even start in it
    env.press("debug_start")
    env.qtbot.waitUntil(lambda: not env.builds.is_busy)
    assert env.model.state is DebugState.IDLE


def test_a_wrong_chip_is_refused(env: Env) -> None:
    env.probe_scenario = "wrong_chip"
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.press("debug_start")
    env.qtbot.waitUntil(lambda: bool(env.errors), timeout=30_000)
    assert "інший чип" in env.errors[0][0]
    assert env.model.state is DebugState.IDLE and not env.session.is_active


def test_breakpoints_are_kept_for_the_project(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 12)
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.window.breakpoint_toggle_requested.emit(env.main, 12)  # the second click clears it
    assert env.settings.project_breakpoints(env.project_dir) == {env.main: (23,)}
    env.project.close_project()
    assert env.model.breakpoints == {}
    env.project.open_project(
        ProjectConfig(env.project_dir, "blinky", "stm32f103c6-minimal", UploadMethod.PROBE_RS)
    )
    assert env.model.breakpoints == {env.main: (23,)}
    env.window.breakpoints_clear_requested.emit()
    assert env.settings.project_breakpoints(env.project_dir) == {}


def test_a_breakpoint_set_during_the_session_holds_at_once(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 20)
    env.press("debug_start")
    env.wait_state(DebugState.STOPPED)
    env.window.breakpoint_toggle_requested.emit(env.main, 30)
    env.qtbot.waitUntil(lambda: env.model.verified(env.main) == (20, 30))
    env.press("debug_start")  # F5 again: continue
    env.qtbot.waitUntil(lambda: env.model.stop is not None and env.model.stop.top.line == 30)


def test_flashing_ends_the_session_first(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.press("debug_start")
    env.wait_state(DebugState.STOPPED)
    # "Build and flash" while the session runs (e.g. from the terminal's shortcut).
    with env.qtbot.waitSignal(
        env.upload.state_changed,
        timeout=30_000,
        check_params_cb=lambda state: state.is_finished,
    ) as finished:
        assert env.uploads.upload()
    assert finished.args[0] is OperationState.SUCCEEDED
    assert env.model.state is DebugState.IDLE and not env.session.is_active


def test_restart_starts_a_new_session(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.press("debug_start")
    env.wait_state(DebugState.STOPPED)
    states: list[DebugState] = []
    env.model.state_changed.connect(states.append)
    env.press("debug_restart")
    env.qtbot.waitUntil(
        lambda: DebugState.BUILDING in states and env.model.state is DebugState.STOPPED,
        timeout=30_000,
    )
    assert states[0] is DebugState.IDLE


def test_restart_during_the_chip_check_starts_over_at_once(env: Env) -> None:
    """No session to stop yet: the restart must not wait for one (and fire much later)."""
    from PySide6.QtCore import QTimer

    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    states: list[DebugState] = []

    def on_state(state: DebugState) -> None:
        states.append(state)
        if state is DebugState.STARTING and states.count(DebugState.STARTING) == 1:
            QTimer.singleShot(0, lambda: env.press("debug_restart"))  # while the chip is checked

    env.model.state_changed.connect(on_state)
    env.press("debug_start")
    env.qtbot.waitUntil(
        lambda: states.count(DebugState.BUILDING) == 2 and env.model.state is DebugState.STOPPED,
        timeout=30_000,
    )
    assert not env.controller._restart_pending


def test_f9_reaching_both_the_menu_and_the_editor_toggles_once(env: Env) -> None:
    env.window.set_screen(Screen.EDITOR)
    env.window.editor_tabs.breakpoint_toggled.emit(env.main, 23)  # Monaco's F9
    env.window._toggle_breakpoint(env.main, 23)  # the menu's F9, a moment later
    assert env.model.lines(env.main) == (23,)


def test_breakpoints_moved_by_an_edit_stay_with_their_code(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.window.editor_tabs.breakpoints_moved.emit(env.main, (26,))  # 3 lines added above
    assert env.model.lines(env.main) == (26,)
    assert env.settings.project_breakpoints(env.project_dir) == {env.main: (26,)}


def test_editor_shortcuts_cannot_flash_during_a_session(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.press("debug_start")
    env.wait_state(DebugState.STOPPED)
    env.window.editor_tabs.command_requested.emit("upload")  # Cmd+U inside the editor
    assert env.upload.state is OperationState.IDLE and env.session.is_active


def test_finished_is_said_only_after_a_session(env: Env) -> None:
    env.window.breakpoint_toggle_requested.emit(env.main, 23)
    env.press("debug_start")
    env.wait_state(DebugState.STOPPED)
    env.press("debug_stop")
    env.wait_state(DebugState.IDLE)
    assert env.window.status_bar.activity_status.text() == "Налагодження завершено"
    env.window.show_message("")
    env.project.close_project()  # back to IDLE without a session: nothing is said
    assert env.window.status_bar.activity_status.text() == ""
