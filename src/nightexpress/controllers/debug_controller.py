"""DebugController: Debug → Start (F5) — build, flash through the ST-Link and stop at the
breakpoints, with the steps, the stack and the variables of the program on the board.

Starting goes like "Build and flash": the build, the probe freed by the RTT reader, the chip
check (DBGMCU_IDCODE, the same refusal of a wrong chip); then probe-rs takes over
(services/debug_session.py): it flashes the program, sets the breakpoints and runs it.

The breakpoints belong to the project: set with a click next to a line number or F9, kept in
the settings, sent to probe-rs during a session. While a session lasts it holds the probe, so
flashing ends it first (``release``, as the RTT reader steps aside).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QObject

from nightexpress.controllers.build_controller import BuildController
from nightexpress.controllers.rtt_controller import RttController
from nightexpress.i18n import N_, _
from nightexpress.models.entities import (
    BuildProfile,
    ChipDefinition,
    DebugLaunch,
    DebugState,
    DebugStop,
    ProbeInfo,
    StackFrame,
    UploadMethod,
)
from nightexpress.models.state import DebugModel, PortsModel, ProjectModel
from nightexpress.services.board_catalog import BoardCatalog
from nightexpress.services.cargo_service import BuildResult
from nightexpress.services.debug_session import DebugSession, held_lines
from nightexpress.services.elf_tools import entry_address
from nightexpress.services.probe_rs import (
    ChipCheck,
    ProbeRsError,
    ProbeRsService,
    describe_dev_id,
)
from nightexpress.services.rtt_service import has_rtt
from nightexpress.services.settings_store import SettingsStore
from nightexpress.views.main_window import MainWindow
from nightexpress.views.panels.debug_panel import IDLE_TEXT, RUNNING_TEXT
from nightexpress.views.toast import ToastKind

STARTING_TEXT = N_("Прошиваю й запускаю налагодження…")


class DebugController(QObject):
    def __init__(
        self,
        window: MainWindow,
        project_model: ProjectModel,
        debug_model: DebugModel,
        ports_model: PortsModel,
        catalog: BoardCatalog,
        builds: BuildController,
        probe_rs: ProbeRsService,
        session: DebugSession,
        probe_command: Callable[[], Sequence[str] | None],
        rtt: RttController | None = None,
        settings: SettingsStore | None = None,
        is_busy: Callable[[], bool] = lambda: False,
        install_hint: str = "",
    ) -> None:
        super().__init__(window)
        self._window = window
        self._panel = window.debug_panel
        self._project = project_model
        self._model = debug_model
        self._ports = ports_model
        self._catalog = catalog
        self._builds = builds
        self._probe_rs = probe_rs
        self._session = session
        self._probe_command = probe_command
        self._rtt = rtt
        self._settings = settings
        self._is_busy = is_busy
        self._install_hint = install_hint
        self._probe: ProbeInfo | None = None
        self._elf: Path | None = None
        self._checking_chip = False
        self._restart_pending = False
        self._after_end: list[Callable[[], None]] = []

        window.debug_command.connect(self.command)
        window.breakpoint_toggle_requested.connect(self.toggle_breakpoint)
        window.breakpoints_clear_requested.connect(self.clear_breakpoints)
        # An edit moved breakpoints with their code: keep them there (the running program is
        # the old build, so nothing is sent to the session).
        window.breakpoints_moved.connect(self._model.set_lines)
        self._panel.frame_selected.connect(self._on_frame_selected)
        self._panel.variables_requested.connect(self._on_variables_requested)
        builds.build_finished.connect(self._on_built)
        probe_rs.chip_checked.connect(self._on_chip_checked)
        session.started.connect(lambda: self._model.set_state(DebugState.RUNNING))
        session.continued.connect(self._on_continued)
        session.stopped.connect(self._on_stopped)
        session.terminated.connect(self._on_terminated)
        session.breakpoints_verified.connect(self._on_breakpoints_verified)
        session.output.connect(window.flash_panel.append_line)
        session.rtt.connect(window.rtt_panel.output.append_line)
        debug_model.state_changed.connect(self._on_state_changed)
        debug_model.stop_changed.connect(self._on_stop_changed)
        debug_model.breakpoints_changed.connect(self._on_breakpoints_changed)
        project_model.config_changed.connect(self._on_project_changed)
        self._on_state_changed(debug_model.state)
        self._on_project_changed(project_model.config)

    @property
    def state(self) -> DebugState:
        return self._model.state

    @property
    def in_session(self) -> bool:
        return self._model.state is not DebugState.IDLE

    # --- commands ---------------------------------------------------------------------------

    def command(self, name: str) -> None:
        """One of main_window.DEBUG_COMMANDS (menu, keys, toolbar)."""
        state = self._model.state
        if name == "debug_start":
            if state is DebugState.IDLE:
                self.start()
            elif state is DebugState.STOPPED:
                self._session.continue_()
        elif name == "debug_stop":
            self.stop()
        elif name == "debug_restart" and state.in_session:
            if self._session.is_active:
                self._restart_pending = True  # start again once probe-rs has let go
                self._session.stop()
            elif self._checking_chip:  # no session yet: nothing to wait for
                self.stop()
                self.start()
        elif name == "debug_pause" and state is DebugState.RUNNING:
            self._session.pause()
        elif state is DebugState.STOPPED:
            step = {
                "step_over": self._session.step_over,
                "step_in": self._session.step_in,
                "step_out": self._session.step_out,
            }.get(name)
            if step is not None:
                step()

    def start(self) -> bool:
        """Build, check the chip, then let probe-rs flash and debug. False if it cannot."""
        if self.in_session or self._is_busy():
            return False
        config = self._project.config
        if config is None:
            return False
        try:
            board = self._catalog.get_board(config.board_id)
        except KeyError:
            return False
        if not board.supports(UploadMethod.PROBE_RS):
            self._window.show_error(
                _("Налагодження недоступне"),
                _(
                    "Плата «{board}» не підтримує SWD, а налагоджувати можна лише через ST-Link."
                ).format(board=board.display_name),
            )
            return False
        probe = self._ports.selected
        if not isinstance(probe, ProbeInfo):
            self._window.notify(
                _("Для налагодження потрібен ST-Link"),
                _(
                    "Підключіть ST-Link до комп'ютера й плати та виберіть його в меню "
                    "«Вибрати пристрій»: налагодження працює лише через нього (SWD)."
                ),
                ToastKind.WARNING,
                _("Як підключити ST-Link"),
                lambda: self._window.help_requested.emit("stlink"),
            )
            if self._ports.targets:
                self._window.show_device_menu()
            return False
        command = self._probe_command()
        if not command:
            self._window.show_error(_("probe-rs не знайдено"), self._install_hint)
            return False
        self._probe = probe
        self._restart_pending = False
        # Before the build starts: cargo may fail at once (no project folder), and _on_built
        # only takes the result of a build it is waiting for.
        self._model.set_state(DebugState.BUILDING)
        if not self._builds.verify():
            if self._model.state is DebugState.BUILDING:
                self._model.set_state(DebugState.IDLE)
            return False
        return True

    def stop(self) -> None:
        state = self._model.state
        if state is DebugState.BUILDING:
            self._builds.cancel()
            self._model.set_state(DebugState.IDLE)
        elif state is DebugState.STARTING and self._checking_chip:
            self._checking_chip = False
            self._probe_rs.cancel()
            self._model.set_state(DebugState.IDLE)
        elif state.in_session:
            self._restart_pending = False
            self._session.stop()

    # --- the probe is shared with flashing --------------------------------------------------

    def release(self, then: Callable[[], None]) -> None:
        """Free the probe for flashing (UploadController's ProbeUser): end the session, let the
        RTT reader step aside; ``then`` runs once the probe is free."""

        def after_session() -> None:
            if self._rtt is not None:
                self._rtt.release(then)
            else:
                then()

        if self._session.is_active:
            self._restart_pending = False
            self._after_end.append(after_session)
            self._session.stop()
        else:
            after_session()

    def forget_program(self) -> None:
        if self._rtt is not None:
            self._rtt.forget_program()

    # --- breakpoints ------------------------------------------------------------------------

    def toggle_breakpoint(self, path: Path, line: int) -> None:
        if self._project.config is None or line <= 0:
            return
        path = Path(path)
        self._model.toggle(path, line)
        self._send_breakpoints(path)

    def clear_breakpoints(self) -> None:
        paths = list(self._model.breakpoints)
        self._model.set_all({})
        for path in paths:
            self._send_breakpoints(path)

    def _send_breakpoints(self, path: Path) -> None:
        """What the user changed goes to a running session at once."""
        if self._session.is_active and self._model.state is not DebugState.BUILDING:
            self._session.set_breakpoints(path, self._model.lines(path))

    def _on_breakpoints_verified(self, path: Path, moved: dict[int, int | None]) -> None:
        """probe-rs set the breakpoints: one on a line without code moved down to the next line
        that has some, and moves in the editor too."""
        lines = [moved.get(line) or line for line in self._model.lines(path)]
        self._model.set_lines(path, lines)
        self._model.set_verified(path, held_lines(moved))

    def _on_breakpoints_changed(self, path: Path) -> None:
        lines = self._model.lines(path)
        verified = self._model.verified(path)
        self._show_breakpoints(path, lines, lines if verified is None else verified)
        config = self._project.config
        if self._settings is not None and config is not None:
            self._settings.set_project_breakpoints(config.root_path, self._model.breakpoints)

    def _show_breakpoints(self, path: Path, lines: Sequence[int], verified: Sequence[int]) -> None:
        editor = self._window.editor_tabs.editor
        show = getattr(editor, "set_breakpoints", None)  # the Monaco editor (not the fallback)
        if show is not None:
            show(path, lines, verified)

    def _on_project_changed(self, config: object) -> None:
        if self.in_session:
            self.stop()
        path = getattr(config, "root_path", None)
        stored = (
            self._settings.project_breakpoints(path)
            if self._settings is not None and path is not None
            else {}
        )
        self._model.set_all(stored)

    # --- starting ---------------------------------------------------------------------------

    def _on_built(self, result: BuildResult) -> None:
        if self._model.state is not DebugState.BUILDING:
            return
        if not result.success or result.elf_path is None:
            self._model.set_state(DebugState.IDLE)
            return
        self._elf = result.elf_path
        self._model.set_state(DebugState.STARTING)
        self._window.show_flash_log()
        self._window.flash_panel.append_line(_("Налагодження: перевіряю чип…"))
        if self._project.build_profile is BuildProfile.RELEASE:
            self._window.flash_panel.append_line(
                _(
                    "Профіль release: компілятор оптимізує код, тож кроки можуть стрибати, а "
                    "частина змінних — бути «optimized out». Для налагодження зручніший dev."
                )
            )
        self._checking_chip = True
        if self._rtt is not None:
            self._rtt.release(self._check_chip)
        else:
            self._check_chip()

    def _check_chip(self) -> None:
        chip = self._chip()
        command = self._probe_command()
        if not self._checking_chip or chip is None or self._probe is None or not command:
            return
        self._probe_rs.set_command(command)
        self._probe_rs.check_chip(
            chip.probe_rs_name, self._probe.selector, chip.idcode_address, chip.dev_id
        )

    def _on_chip_checked(self, check: ChipCheck) -> None:
        if not self._checking_chip:
            return  # a check of "Build and flash"
        self._checking_chip = False
        chip, probe, elf, config = self._chip(), self._probe, self._elf, self._project.config
        if chip is None or probe is None or elf is None or config is None:
            self._model.set_state(DebugState.IDLE)
            return
        if check.error is not None:
            self._fail(check.error)
            return
        if not check.ok:
            found = describe_dev_id(check.dev_id) if check.dev_id else _("нічого (0)")
            self._window.show_error(
                _("Налагодження скасовано: підключено інший чип"),
                _(
                    "Проєкт зібрано для {chip} (DEV_ID 0x{dev_id:03X}), а підключено: {found}. "
                    "Перевірте плату або виберіть іншу плату для проєкту."
                ).format(chip=chip.id, dev_id=chip.dev_id, found=found),
            )
            self._model.set_state(DebugState.IDLE)
            return
        command = self._probe_command()
        if not command:
            self._model.set_state(DebugState.IDLE)
            return
        rtt = has_rtt(elf)
        if rtt:
            self._window.rtt_panel.output.clear()
        self._window.flash_panel.append_line(
            _("Чип: {chip} ✓. probe-rs прошиває плату й ставить точки зупинки…").format(
                chip=describe_dev_id(chip.dev_id)
            )
        )
        self._session.start(
            command,
            DebugLaunch(
                elf=elf,
                chip=chip.probe_rs_name,
                probe=probe.selector,
                cwd=config.path,
                rtt=rtt,
                breakpoints=self._model.breakpoints,
                entry_address=entry_address(elf),
            ),
        )

    def _chip(self) -> ChipDefinition | None:
        config = self._project.config
        if config is None:
            return None
        try:
            return self._catalog.chip_for(self._catalog.get_board(config.board_id))
        except KeyError:
            return None

    # --- the session ------------------------------------------------------------------------

    def _on_continued(self) -> None:
        if self._model.state.in_session:
            self._model.set_state(DebugState.RUNNING)

    def _on_stopped(self, stop: DebugStop) -> None:
        self._model.set_state(DebugState.STOPPED)
        self._model.set_stop(stop)

    def _on_terminated(self, error: ProbeRsError | None) -> None:
        restart = self._restart_pending and error is None
        self._restart_pending = False
        self._model.set_state(DebugState.IDLE)
        if error is not None:
            self._fail(error)
        elif not restart:
            self._window.show_message(_("Налагодження завершено"))
        callbacks, self._after_end = self._after_end, []
        for callback in callbacks:
            callback()
        if restart:
            self.start()

    def _fail(self, error: ProbeRsError) -> None:
        self._model.set_state(DebugState.IDLE)
        self._window.flash_panel.append_line(error.details or error.hint)
        self._window.show_error(_("Налагодження зупинилося"), error.hint)

    # --- what is shown ----------------------------------------------------------------------

    def _on_state_changed(self, state: DebugState) -> None:
        self._window.set_debug_state(state)
        if state is DebugState.IDLE:
            self._panel.show_message(IDLE_TEXT)
            self._set_execution_line(None, None)
        elif state is DebugState.STARTING:
            self._panel.show_message(STARTING_TEXT)
            self._window.show_activity(STARTING_TEXT)
        elif state is DebugState.RUNNING:
            self._panel.show_message(RUNNING_TEXT)
            self._set_execution_line(None, None)
            self._window.show_message(_("Налагодження: програма виконується"), 0)

    def _on_stop_changed(self, stop: DebugStop | None) -> None:
        if stop is None:
            return
        self._panel.show_stop(stop)
        self._window.show_debug_tab()
        top = stop.top
        if top is not None and top.path is not None and top.line > 0:
            self._show_frame(top)
            self._window.show_message(
                _("Налагодження: зупинено в {file}:{line}").format(
                    file=top.path.name, line=top.line
                ),
                0,
            )
        else:
            self._set_execution_line(None, None)
            self._window.show_message(_("Налагодження: зупинено"), 0)

    def _show_frame(self, frame: StackFrame) -> None:
        if frame.path is None or frame.line <= 0 or not frame.path.is_file():
            return
        self._builds.reveal_location(str(frame.path), frame.line)
        self._set_execution_line(frame.path, frame.line)

    def _set_execution_line(self, path: Path | None, line: int | None) -> None:
        show = getattr(self._window.editor_tabs.editor, "set_execution_line", None)
        if show is not None:
            show(path, line)

    def _on_frame_selected(self, frame: StackFrame) -> None:
        if self._model.state is not DebugState.STOPPED:
            return
        self._session.scopes(frame, self._panel.show_scopes)
        self._show_frame(frame)

    def _on_variables_requested(self, reference: int) -> None:
        if self._model.state is DebugState.STOPPED:
            self._session.variables(
                reference, lambda found: self._panel.show_children(reference, found)
            )
