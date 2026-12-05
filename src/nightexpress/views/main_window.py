"""Main window: the start screen or the editor of the open project.

The window only renders state and turns user actions into intent signals; controllers decide
what happens. Edit-menu actions are the exception: they act on the editor directly.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from enum import Enum
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QProcess,
    QRect,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDesktopServices,
    QGuiApplication,
    QKeySequence,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QInputDialog,
    QMainWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nightexpress import system
from nightexpress.i18n import N_, Text, _, live, redo_on_switch, resolve
from nightexpress.models.entities import (
    BoardDefinition,
    ChipDefinition,
    DebugState,
    ExampleDefinition,
    RecentProject,
    UploadMethod,
)
from nightexpress.models.entities.font import FontArea
from nightexpress.models.entities.project import WorkspacePackage
from nightexpress.models.state import Screen
from nightexpress.views import formatting
from nightexpress.views.action_state import EXCLUSIVE_ACTIONS, ActionContext, action_states
from nightexpress.views.board_picker import SearchFunction
from nightexpress.views.bottom_panel_view import (
    BUILD_TAB,
    DEBUG_TAB,
    FLASH_TAB,
    PROBLEMS_TAB,
    UART_TAB,
    BottomPanelView,
)
from nightexpress.views.dialogs.about_dialog import AboutDialog
from nightexpress.views.dialogs.board_chooser import BoardChooserDialog
from nightexpress.views.dialogs.boot_mode_dialog import BootModeDialog
from nightexpress.views.dialogs.help_dialog import HelpDialog
from nightexpress.views.dialogs.quick_open import QuickOpenDialog
from nightexpress.views.dialogs.settings_dialog import SettingsDialog
from nightexpress.views.dialogs.shortcuts_dialog import ShortcutsDialog
from nightexpress.views.editor.editor_tabs import EditorTabsView
from nightexpress.views.editor.monaco_editor import EditorAction, MonacoEditor
from nightexpress.views.file_tree_view import FileTreeView
from nightexpress.views.formatting import native_shortcut
from nightexpress.views.header_bar import HeaderBar
from nightexpress.views.mac_window import (
    extend_into_title_bar,
    make_unified_title_bar,
    set_title_bar_toolbar_visible,
    traffic_lights_end,
    uses_title_bar,
)
from nightexpress.views.menu_spec import MENUS, SEPARATOR, Item, Submenu
from nightexpress.views.panels.target_panel import TargetPanel
from nightexpress.views.status_bar_view import StatusBarView
from nightexpress.views.theme import palette
from nightexpress.views.tips import Tip, TipTour, widget_rect
from nightexpress.views.toast import Toast, ToastHost, ToastKind
from nightexpress.views.toolbar_view import ToolbarView
from nightexpress.views.welcome_view import WelcomeView
from nightexpress.views.widgets import (
    ActivityBar,
    Panel,
)

COMMAND_DEBOUNCE_S = 0.3  # a shortcut may reach both Qt and Monaco; act on it once
# Commands pressed in series (and auto-repeated while the key is held): only the echo of the
# same key press, which arrives within milliseconds, is dropped.
REPEATABLE_COMMANDS = frozenset(
    {"zoom_in", "zoom_out", "next_tab", "previous_tab", "next_problem", "previous_problem"}
)
REPEATABLE_DEBOUNCE_S = 0.02

# The debugger's commands (the Debug menu, its keys and the toolbar's debug buttons).
DEBUG_COMMANDS = (
    "debug_start",  # F5: start debugging, or continue when stopped
    "debug_stop",
    "debug_restart",
    "debug_pause",
    "step_over",
    "step_in",
    "step_out",
)


class SaveChoice(Enum):
    SAVE = "save"
    DISCARD = "discard"
    CANCEL = "cancel"


LAYOUT_VERSION = 2  # bump when the default panel sizes change: older saved sizes are dropped
EDITOR_MIN_WIDTH = 520
EDITOR_MIN_HEIGHT = 320  # the editor row; the bottom panel gives way before it


_MAC = system.IS_MAC
# Keys handled inside Monaco and xterm.js (not menu actions), shown on the shortcuts page.
EDITOR_SHORTCUTS = [
    (N_("Знайти"), native_shortcut("Ctrl+F")),
    (N_("Замінити"), native_shortcut("Ctrl+Alt+F" if _MAC else "Ctrl+H")),
    (N_("Перейти до рядка"), native_shortcut("Meta+G" if _MAC else "Ctrl+G")),
    (N_("Закоментувати рядок"), native_shortcut("Ctrl+/")),
    (N_("Наступне таке саме слово"), native_shortcut("Ctrl+D")),
    (
        N_("Перемістити рядок вгору / вниз"),
        native_shortcut("Alt+Up") + " / " + native_shortcut("Alt+Down"),
    ),
    (N_("Палітра команд"), "F1"),
]
TERMINAL_SHORTCUTS = [
    (N_("Перервати команду"), native_shortcut("Meta+C" if _MAC else "Ctrl+C")),
    (N_("Копіювати виділене"), native_shortcut("Ctrl+C" if _MAC else "Ctrl+Shift+C")),
    (N_("Вставити"), native_shortcut("Ctrl+V" if _MAC else "Ctrl+Shift+V")),
    *([(N_("Очистити"), native_shortcut("Ctrl+K"))] if _MAC else []),
]


class MainWindow(QMainWindow):
    new_project_requested = Signal()
    example_requested = Signal(str)  # example id: "File → Examples"
    open_project_requested = Signal()
    open_recent_requested = Signal(object)  # Path
    close_project_requested = Signal()
    new_file_requested = Signal()
    quick_open_requested = Signal()  # "Go to file…"
    project_search_requested = Signal(bool)  # show search, optionally with replacement
    workspace_package_requested = Signal()
    file_chosen = Signal(object)  # Path picked in the quick-open list
    save_requested = Signal()
    save_all_requested = Signal()
    format_requested = Signal()  # Edit → Format document (rustfmt)
    verify_requested = Signal()  # "Build"
    upload_requested = Signal()  # "Build and flash"
    serial_monitor_requested = Signal()
    clean_requested = Signal()
    change_board_requested = Signal()
    add_module_requested = Signal()  # Build → Add module…
    debug_command = Signal(str)  # one of DEBUG_COMMANDS
    breakpoint_toggle_requested = Signal(object, int)  # Path, 1-based line (F9 at the cursor)
    breakpoints_moved = Signal(object, object)  # Path, lines: an edit moved them with the code
    breakpoints_clear_requested = Signal()
    stop_requested = Signal()
    reveal_project_requested = Signal()
    external_terminal_requested = Signal()  # open the OS terminal in the project folder
    check_tools_requested = Signal()
    tools_dialog_requested = Signal()  # the dialog with every tool and how to install it
    # Cmd+= / Cmd+- / Cmd+0: the area that has the keyboard focus, and +1 / -1 / 0 (= default)
    font_size_step_requested = Signal(object, int)
    home_requested = Signal()
    settings_requested = Signal()
    help_requested = Signal(str)  # topic id
    about_requested = Signal()

    def __init__(
        self,
        app_name: str,
        version: str,
        parent: QWidget | None = None,
        editor: MonacoEditor | None = None,
    ) -> None:
        super().__init__(parent)
        # macOS: the menus go to the system menu bar and the header row is the title bar. Set
        # first: Qt calls changeEvent while the window is still being built.
        self._in_title_bar = uses_title_bar()
        self._debug_state = DebugState.IDLE
        self._has_project = False
        self._busy = False
        self._cursor_line = 1  # of the active file, for F9 from the menu
        self.help_dialog: HelpDialog | None = None
        self._title_bar_made = False
        self.setObjectName("MainWindow")
        self._app_name = app_name
        self._version = version
        self.about_requested.connect(self.show_about)
        self.setWindowTitle(app_name)
        self.setMinimumSize(1100, 700)
        self.resize(1536, 1000)
        self._last_command: tuple[str, float] = ("", 0.0)
        self.tour: TipTour | None = None  # the first-run tips, while shown
        self._main_sizes_before_maximize: list[int] | None = None
        self.confirm_close: Callable[[], bool] | None = None  # set by the controller

        self.menu_bar = QMenuBar(self)
        self._build_menus()
        if self._in_title_bar:
            extend_into_title_bar(self)
        self.header = HeaderBar(app_name, self.menu_bar, self, in_title_bar=self._in_title_bar)
        self.header.home_button.clicked.connect(self.home_requested)
        self.setMenuWidget(self.header)

        self.welcome = WelcomeView(self)
        self.welcome.new_project_requested.connect(self.new_project_requested)
        self.welcome.open_project_requested.connect(self.open_project_requested)
        self.welcome.open_recent_requested.connect(self.open_recent_requested)
        self.welcome.check_tools_requested.connect(self.check_tools_requested)
        self.welcome.tools_dialog_requested.connect(self.tools_dialog_requested)
        self.settings_dialog = SettingsDialog(self)
        self.settings_dialog.application.check_tools_requested.connect(self.check_tools_requested)
        self.welcome.example_requested.connect(self.example_requested)

        self.editor_page = self._build_editor_page(editor)
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.editor_page)
        self.setCentralWidget(self.stack)

        self.status_bar = StatusBarView(f"{app_name} {version}", self)
        self.setStatusBar(self.status_bar)
        self.status_bar.tools_clicked.connect(self.tools_dialog_requested)
        self.status_bar.device_clicked.connect(self.show_device_menu)
        self.status_bar.problems_clicked.connect(self.show_problems)
        self.status_bar.cursor_clicked.connect(
            lambda: self.editor_tabs.trigger_action(EditorAction.GO_TO_LINE)
        )
        self.status_bar.activity_clicked.connect(self.show_bottom_tab)
        self.set_connection(None)
        self.toasts = ToastHost(self, lambda: self.status_bar.height())
        self.set_screen(Screen.WELCOME)
        self.set_project(None, None)

    # --- construction ----------------------------------------------------------------------

    def _build_editor_page(self, editor: MonacoEditor | None) -> QWidget:
        page = QWidget(self)
        page.setObjectName("editorPage")

        self.toolbar = ToolbarView(page)
        self.toolbar.verify_requested.connect(lambda: self._command("verify"))
        self.toolbar.upload_requested.connect(lambda: self._command("upload"))
        self.toolbar.stop_requested.connect(self.stop_requested)
        self.toolbar.debug_command.connect(self._command)
        self.activity_bar = ActivityBar(page)
        self.toolbar.open_project_requested.connect(self.open_project_requested)
        self.toolbar.project_selected.connect(self.open_recent_requested)

        self.file_tree = FileTreeView(page)
        self.project_panel = Panel(N_("Проєкт"), self.file_tree, page)
        self.new_file_button = self.project_panel.add_tool_button("plus", N_("Новий файл"))
        self.open_folder_button = self.project_panel.add_tool_button(
            "folder", N_("Відкрити проєкт")
        )
        self.new_file_button.clicked.connect(self.new_file_requested)
        self.open_folder_button.clicked.connect(self.open_project_requested)
        self.project_menu_button = self.project_panel.add_tool_button("ellipsis", N_("Ще"))
        self.project_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.project_menu = QMenu(self.project_menu_button)
        self.show_service_action = self.project_menu.addAction("")
        live(self.show_service_action.setText, N_("Показати службові файли"))
        self.show_service_action.setCheckable(True)
        self.show_service_action.setChecked(self.file_tree.shows_service_files)
        self.show_service_action.setToolTip("Cargo.lock, .cargo, .gitignore, rust-toolchain.toml")
        self.show_service_action.toggled.connect(self.file_tree.set_show_service_files)
        self.file_tree.show_service_changed.connect(self.show_service_action.setChecked)
        self.show_build_dir_action = self.project_menu.addAction("")
        live(self.show_build_dir_action.setText, N_("Показати теку збірки (target)"))
        self.show_build_dir_action.setCheckable(True)
        self.show_build_dir_action.setChecked(self.file_tree.shows_build_dir)
        live(
            self.show_build_dir_action.setToolTip,
            N_("Результати збірки Cargo: файли .elf, .bin та проміжні"),
        )
        self.show_build_dir_action.toggled.connect(self.file_tree.set_show_build_dir)
        self.file_tree.show_build_dir_changed.connect(self.show_build_dir_action.setChecked)
        live(
            self.project_menu.addAction("", self.file_tree.collapse_folders).setText,
            N_("Згорнути все"),
        )
        self.project_menu_button.setMenu(self.project_menu)
        self.file_tree.path_copied.connect(
            lambda text: self.show_message(_("Скопійовано: {text}").format(text=text))
        )
        self.file_tree.reveal_requested.connect(
            lambda path: self.reveal_in_file_manager(path, select=True)
        )

        self.editor_tabs = EditorTabsView(page, editor)
        self.editor_tabs.command_requested.connect(self._command)
        # A click next to a line number, or F9 inside the editor (it knows the cursor line).
        self.editor_tabs.breakpoint_toggled.connect(self._toggle_breakpoint)
        self.editor_tabs.breakpoints_moved.connect(self.breakpoints_moved)
        self.editor_tabs.cursor_moved.connect(self.set_cursor_position)
        self.editor_tabs.editing_changed.connect(
            lambda editing: self.status_bar.show_cursor_position(
                editing and self.current_screen is Screen.EDITOR
            )
        )
        self.editor_tabs.reveal_in_tree_requested.connect(self.reveal_in_tree)
        self.editor_tabs.markdown_file_requested.connect(self.file_chosen)
        self.editor_tabs.path_copied.connect(
            lambda text: self.show_message(_("Скопійовано: {text}").format(text=text))
        )
        self.quick_open = QuickOpenDialog(self)
        self.quick_open.file_chosen.connect(self.file_chosen)
        self.editor_panel = QFrame(page)
        self.editor_panel.setObjectName("panel")
        editor_layout = QVBoxLayout(self.editor_panel)
        editor_layout.setContentsMargins(1, 1, 1, 1)
        editor_layout.addWidget(self.editor_tabs)

        self.target_view = TargetPanel(page)
        self.target_view.help_requested.connect(self.help_requested)
        self.target_view.pin_copied.connect(
            lambda pin: self.show_message(_("Скопійовано: {text}").format(text=pin))
        )
        self.target_panel = Panel(N_("Ціль"), self.target_view, page)

        self.bottom_panel = BottomPanelView(page)
        bottom = self.bottom_panel
        # The panels stay reachable from the window: the controllers fill them.
        self.problems_panel = bottom.problems_panel
        self.output_panel = bottom.output_panel
        self.flash_panel = bottom.flash_panel
        self.uart_panel = bottom.uart_panel
        self.rtt_panel = bottom.rtt_panel
        self.debug_panel = bottom.debug_panel
        self.terminal_panel = bottom.terminal_panel
        self.problems_panel.counts_changed.connect(self.set_problem_counts)
        self.problems_panel.code_help_requested.connect(self.open_url)
        self.terminal_panel.command_requested.connect(self._command)
        self.terminal_panel.copied.connect(lambda: self.show_message(_("Скопійовано")))
        bottom.message.connect(self.show_message)
        bottom.maximize_toggled.connect(
            lambda: self.set_bottom_maximized(not self.bottom_maximized)
        )

        self.top_splitter = QSplitter(Qt.Orientation.Horizontal, page)
        for widget in (self.project_panel, self.editor_panel, self.target_panel):
            self.top_splitter.addWidget(widget)
        self.top_splitter.setSizes([260, 960, 300])
        self.top_splitter.setStretchFactor(1, 1)
        # The editor is the point of the window: in a small window the side panels give way
        # first, down to their own minimums.
        self.project_panel.setMinimumWidth(200)
        self.editor_panel.setMinimumWidth(EDITOR_MIN_WIDTH)
        self.target_panel.setMinimumWidth(240)
        self.main_splitter = QSplitter(Qt.Orientation.Vertical, page)
        self.main_splitter.addWidget(self.top_splitter)
        self.main_splitter.addWidget(self.bottom_panel)
        self.main_splitter.setSizes([640, 240])
        self.main_splitter.setStretchFactor(0, 1)
        self.top_splitter.setMinimumHeight(EDITOR_MIN_HEIGHT)
        for splitter in (self.top_splitter, self.main_splitter):
            splitter.setHandleWidth(8)
            splitter.setChildrenCollapsible(False)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 0, 4, 4)
        layout.setSpacing(0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.activity_bar)
        layout.addSpacing(4)
        layout.addWidget(self.main_splitter, 1)
        return page

    @property
    def bottom_maximized(self) -> bool:
        return self.top_splitter.isHidden()

    def set_bottom_maximized(self, maximized: bool) -> None:
        if maximized and not self.bottom_maximized:
            # The hidden row reports a height of 0: keep the real one for layout_state().
            self._main_sizes_before_maximize = self.main_splitter.sizes()
        self.top_splitter.setVisible(not maximized)
        if maximized:
            self.bottom_panel.setVisible(True)
            self.actions_by_name["toggle_bottom"].setChecked(True)

    def _action(
        self,
        menu: QMenu,
        text: Text,
        slot: object,
        shortcut: QKeySequence | QKeySequence.StandardKey | str | None = None,
        role: QAction.MenuRole | None = None,
    ) -> QAction:
        action = QAction(self)
        live(action.setText, text)
        # macOS hides shortcuts in every menu except the system menu bar; ours is in the window.
        action.setShortcutVisibleInContextMenu(True)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        if role is not None:
            action.setMenuRole(role)
        action.triggered.connect(slot)  # type: ignore[arg-type]
        menu.addAction(action)
        return action

    def _menu(self, parent: QMenuBar | QMenu, title: Text) -> QMenu:
        menu = parent.addMenu("")
        live(menu.setTitle, title)
        return menu

    def _build_menus(self) -> None:
        """The menu bar from views/menu_spec.py; each action is kept under its key."""
        self.actions_by_name: dict[str, QAction] = {}
        self._editor_menus: list[QMenu] = []  # hidden on the start screen
        for spec in MENUS:
            menu = self._menu(self.menu_bar, spec.title)
            menu.setToolTipsVisible(spec.tooltips)
            if spec.attr is not None:
                setattr(self, spec.attr, menu)
            if spec.editor_only:
                self._editor_menus.append(menu)
            for entry in spec.items:
                if entry is SEPARATOR:
                    menu.addSeparator()
                elif isinstance(entry, Submenu):
                    submenu = self._menu(menu, entry.title)
                    submenu.setToolTipsVisible(entry.tooltips)
                    setattr(self, entry.attr, submenu)
                else:
                    self.actions_by_name[entry.key] = self._menu_action(menu, entry)
        self.set_examples([], None)

    def _menu_action(self, menu: QMenu, item: Item) -> QAction:
        """One menu action wired to what its Item says it does (see views/menu_spec.py)."""
        args = item.args
        slot: Callable[..., None]
        if item.command is not None:
            command = item.command
            slot = lambda _=False: self._command(command)  # noqa: E731
        elif item.signal is not None:
            signal = getattr(self, item.signal)
            slot = lambda _=False: signal.emit(*args)  # noqa: E731
        elif item.slot is not None:
            method = item.slot
            # Looked up when triggered, not now: tests replace methods on the instance.
            slot = lambda _=False: getattr(self, method)(*args)  # noqa: E731
        elif item.editor is not None:
            editor_action = item.editor
            slot = lambda _=False: self.editor_tabs.trigger_action(editor_action)  # noqa: E731
        else:  # a panel switch
            key = item.key
            slot = lambda checked: self._toggle_panel(key, checked)  # noqa: E731
        action = self._action(menu, item.text, slot, role=item.role)
        # A standard key the platform has no binding for (Quit off macOS) is no shortcut at all.
        keys = [QKeySequence(shortcut) for shortcut in item.shortcuts]
        action.setShortcuts([key for key in keys if not key.isEmpty()])
        if item.toggle:
            action.setCheckable(True)
            action.setChecked(True)
        action.setVisible(item.visible)
        return action

    # --- commands --------------------------------------------------------------------------

    def _command(self, name: str) -> None:
        now = time.monotonic()
        last_name, last_time = self._last_command
        window = REPEATABLE_DEBOUNCE_S if name in REPEATABLE_COMMANDS else COMMAND_DEBOUNCE_S
        if name == last_name and now - last_time < window:
            return
        self._last_command = (name, now)
        # Shortcuts pressed inside the editor arrive here even when the menu has them off: a
        # build or a flash must not start while a debug session holds the probe.
        if name in EXCLUSIVE_ACTIONS and self._debug_state.in_session:
            return
        handler = self._command_handlers().get(name)
        if handler is not None:
            handler()

    def _command_handlers(self) -> dict[str, Callable[[], object]]:
        """What each command does: from the menus, Monaco's keys and the terminal's."""
        return {
            "save": self.save_requested.emit,
            "save_all": self.save_all_requested.emit,
            "format": self.format_requested.emit,
            "verify": self.verify_requested.emit,
            "upload": self.upload_requested.emit,
            "serial_monitor": self.serial_monitor_requested.emit,
            "quick_open": self.quick_open_requested.emit,
            "project_search": lambda: self.project_search_requested.emit(False),
            "project_replace": lambda: self.project_search_requested.emit(True),
            "close_tab": self._close_current_tab,
            "next_tab": lambda: self.editor_tabs.select_next(1),
            "previous_tab": lambda: self.editor_tabs.select_next(-1),
            "toggle_bottom": self.actions_by_name["toggle_bottom"].trigger,
            "focus_tree": self.focus_file_tree,
            "zoom_in": lambda: self.font_size_step_requested.emit(self.focused_font_area(), 1),
            "zoom_out": lambda: self.font_size_step_requested.emit(self.focused_font_area(), -1),
            "zoom_reset": lambda: self.font_size_step_requested.emit(self.focused_font_area(), 0),
            "find_in_panel": self.bottom_panel.log_toolbar.open_search,  # Cmd+F inside the terminal
            "next_problem": lambda: self.go_to_problem(1),
            "previous_problem": lambda: self.go_to_problem(-1),
            "toggle_breakpoint": self._toggle_breakpoint_at_cursor,
            **{command: lambda c=command: self.debug_command.emit(c) for command in DEBUG_COMMANDS},
        }

    def _toggle_breakpoint_at_cursor(self) -> None:
        path = self.editor_tabs.current_path
        if path is not None and self.current_screen is Screen.EDITOR:
            self._toggle_breakpoint(path, self._cursor_line)

    def _toggle_breakpoint(self, path: Path, line: int) -> None:
        """F9 reaches both the menu's shortcut and Monaco: toggle the line once."""
        now = time.monotonic()
        last = getattr(self, "_last_breakpoint_toggle", None)
        if last is not None and last[:2] == (path, line) and now - last[2] < COMMAND_DEBOUNCE_S:
            return
        self._last_breakpoint_toggle = (path, line, now)
        self.breakpoint_toggle_requested.emit(path, line)

    # --- debugging --------------------------------------------------------------------------

    def set_debug_state(self, state: DebugState) -> None:
        """Which debugger commands make sense now; the toolbar shows the session's buttons."""
        self._debug_state = state
        live(
            self.actions_by_name["debug_start"].setText,
            N_("Продовжити") if state is DebugState.STOPPED else N_("Почати налагодження"),
        )
        self._refresh_actions()
        self.toolbar.set_debug_state(state)

    def _refresh_actions(self) -> None:
        """Apply the availability rules (views/action_state.py) to the menu actions."""
        context = ActionContext(self._has_project, self._busy, self._debug_state)
        for name, enabled in action_states(context).items():
            self.actions_by_name[name].setEnabled(enabled)

    def show_debug_tab(self) -> None:
        self.show_bottom_tab(DEBUG_TAB)

    def _close_current_tab(self) -> None:
        path = self.editor_tabs.current_path
        if path is not None and self.current_screen is Screen.EDITOR:
            self.editor_tabs.tab_close_requested.emit(path)

    def reveal_in_tree(self, path: Path) -> None:
        self.project_panel.setVisible(True)
        self.actions_by_name["toggle_project"].setChecked(True)
        self.file_tree.reveal_path(path)

    def show_quick_open(self, root: Path, files: Sequence[Path]) -> None:
        """Open the quick-open list over the editor; the choice comes back as file_chosen."""
        self.quick_open.open(root, files, self.editor_panel)

    # --- remembered layout (U8.1) -------------------------------------------------------------

    PANEL_KEYS = ("toggle_project", "toggle_target", "toggle_bottom")

    def layout_state(self) -> dict[str, object]:
        """What to remember between runs: panel sizes, hidden panels, the bottom tab."""
        main = self.main_splitter.sizes()
        if self.bottom_maximized:
            # Not the maximized state itself: the next run starts with the editor visible.
            before = self._main_sizes_before_maximize
            main = before if before and all(size > 0 for size in before) else None
        return {
            "version": LAYOUT_VERSION,
            "top": self.top_splitter.sizes(),
            "main": main,
            "panels": {key: self.actions_by_name[key].isChecked() for key in self.PANEL_KEYS},
            "bottom_tab": self.bottom_panel.current_tab_name(),
        }

    def restore_layout(self, state: dict[str, object]) -> None:
        """Apply a layout_state(); anything missing or malformed keeps the default."""

        def sizes(value: object, count: int) -> list[int] | None:
            if (
                isinstance(value, list)
                and len(value) == count
                and all(isinstance(v, int) and v >= 0 for v in value)
                and sum(value) > 0
            ):
                return value
            return None

        # Sizes saved for an older default layout would bring its proportions back.
        current = state.get("version") == LAYOUT_VERSION
        if current and (top := sizes(state.get("top"), 3)) is not None:
            self.top_splitter.setSizes(top)
        if current and (main := sizes(state.get("main"), 2)) is not None:
            self.main_splitter.setSizes(main)
        panels = state.get("panels")
        if isinstance(panels, dict):
            for key in self.PANEL_KEYS:
                visible = panels.get(key)
                if isinstance(visible, bool) and visible != self.actions_by_name[key].isChecked():
                    self.actions_by_name[key].trigger()
        self.bottom_panel.select_tab_name(state.get("bottom_tab"))

    def _toggle_panel(self, key: str, visible: bool) -> None:
        panel = {
            "toggle_project": self.project_panel,
            "toggle_target": self.target_panel,
            "toggle_bottom": self.bottom_panel,
        }[key]
        panel.setVisible(visible)
        if key == "toggle_bottom" and not visible and self.bottom_maximized:
            self.set_bottom_maximized(False)  # never leave the window with nothing in it

    # --- state rendering -------------------------------------------------------------------

    def set_screen(self, screen: Screen) -> None:
        editor = screen is Screen.EDITOR
        self.stack.setCurrentWidget(self.editor_page if editor else self.welcome)
        self.header.set_above_sidebar(not editor)
        # The start screen has only the menus that do something there ("File", "Help"), and
        # a simpler status bar. A hidden menu's shortcuts are off too.
        for menu in self._editor_menus:
            menu.menuAction().setVisible(editor)
        self.status_bar.set_screen(editor, self.editor_tabs.is_editing)

    @property
    def current_screen(self) -> Screen:
        return Screen.EDITOR if self.stack.currentWidget() is self.editor_page else Screen.WELCOME

    def set_project(self, name: str | None, root: Path | None) -> None:
        if root is None and self.settings_dialog.isVisible():
            self.settings_dialog.reject()
        self.setWindowTitle(f"{name} — {self._app_name}" if name else self._app_name)
        self.file_tree.set_root(root)
        self.problems_panel.set_project_dir(root)
        self.editor_tabs.markdown_preview.set_project_root(root)
        self.target_view.set_last_upload(None)
        self._has_project = root is not None
        self.set_debug_state(self._debug_state)  # re-applies the action rules

    def set_workspace_package(self, name: str | None) -> None:
        self._workspace_package_name = name
        action = self.actions_by_name["workspace_package"]
        action.setVisible(name is not None)
        live(action.setText, lambda: _("Пакет workspace: {name}…").format(name=name))
        root = self.file_tree.root
        index = self.toolbar.project_combo.findData(root)
        if root is not None and index >= 0:
            self.toolbar.project_combo.setItemText(
                index, f"{name} / {root.name}" if name else root.name
            )

    def ask_workspace_package(
        self,
        root: Path,
        packages: Sequence[WorkspacePackage],
        current: Path | None = None,
    ) -> Path | None:
        labels = [
            f"{p.name} — {p.path.relative_to(root) if p.path.is_relative_to(root) else p.path}"
            for p in packages
        ]
        index = next((i for i, p in enumerate(packages) if p.path == current), 0)
        selected, accepted = QInputDialog.getItem(
            self,
            _("Пакет workspace"),
            _("Виберіть пакет для збірки й прошивання:"),
            labels,
            index,
            False,
        )
        return packages[labels.index(selected)].path if accepted and selected in labels else None

    def set_board(self, board: BoardDefinition | None, chip: ChipDefinition | None) -> None:
        """Show the project's board in the toolbar and the "Target" panel."""
        self.toolbar.set_current_board(board.id if board else None)
        self.toolbar.set_targets(
            [chip.target_triple] if chip else [], chip.target_triple if chip else None
        )
        self.target_view.set_board(board, chip)

    def set_font_size(self, area: FontArea, size: int) -> None:
        """Show the text of ``area`` in ``size`` points, as the settings say."""
        if area is FontArea.EDITOR:
            self.editor_tabs.editor.set_font_size(size)
            self.editor_tabs.markdown_preview.set_font_size(size)
            return
        # Monospace fonts in xterm and Qt look a point larger than Monaco's at the same size,
        # so the same number in the settings looks the same in every area.
        size -= 1
        if area is FontArea.TERMINAL:
            self.terminal_panel.set_font_size(size)
            return
        logs = (self.output_panel, self.flash_panel, self.rtt_panel.output)
        for widget in (self.uart_panel.output,) if area is FontArea.UART else logs:
            font = widget.font()
            font.setPointSize(size)
            widget.setFont(font)

    def focused_font_area(self) -> FontArea:
        """Whose text the font-size keys act on: where the keyboard focus is, else the editor."""
        focus = QApplication.focusWidget()
        for area, owner in (
            (FontArea.TERMINAL, self.terminal_panel),
            (FontArea.UART, self.uart_panel),
            (FontArea.LOGS, self.output_panel),
            (FontArea.LOGS, self.flash_panel),
            (FontArea.LOGS, self.rtt_panel),
        ):
            if focus is not None and (focus is owner or owner.isAncestorOf(focus)):
                return area
        return FontArea.EDITOR

    def set_projects_directory(self, path: Path) -> None:
        self.welcome.set_projects_directory(path)
        self.settings_dialog.application.set_projects_directory(path)

    def set_recent_projects(self, projects: Iterable[RecentProject]) -> None:
        items = list(projects)
        self.welcome.set_recent_projects(items)
        current = self.file_tree.root
        listed = [(p.path, p.name) for p in items]
        package_name = getattr(self, "_workspace_package_name", None)
        if package_name is not None:
            listed = [
                (path, f"{package_name} / {name}" if path == current else name)
                for path, name in listed
            ]
        if current is not None and all(path != current for path, _ in listed):
            listed.insert(0, (current, current.name))
        self.toolbar.set_projects(listed, current)
        self.recent_menu.clear()
        for project in items:
            action = self.recent_menu.addAction(f"{project.name}  —  {project.path.parent}")
            action.triggered.connect(
                lambda _=False, p=project.path: self.open_recent_requested.emit(p)
            )
        self.recent_menu.setEnabled(bool(items))

    @redo_on_switch
    def set_examples(
        self, examples: Iterable[ExampleDefinition], board: BoardDefinition | None
    ) -> None:
        """Fill "File → Examples"; ``board`` is set when the list is filtered by a board."""
        menu = self.examples_menu
        menu.clear()
        items = list(examples)
        if board is not None:
            text = _("Для плати: {board}").format(board=board.display_name)
            menu.addAction(text).setEnabled(False)
            menu.addSeparator()
        for example in items:
            action = menu.addAction(example.title + "…")
            action.setToolTip(example.description)
            action.setStatusTip(example.description)
            action.triggered.connect(
                lambda _=False, example_id=example.id: self.example_requested.emit(example_id)
            )
        if not items:
            menu.addAction(_("Для цієї плати ще немає прикладів")).setEnabled(False)

    def set_busy(self, busy: bool, operation: str | None = None) -> None:
        """A build or upload is running: block conflicting commands, allow Stop.

        ``operation`` ("verify" / "upload") names the toolbar button that becomes "Stop".
        """
        self._busy = busy
        self.toolbar.set_busy(busy, operation)
        self.settings_dialog.profile_combo.setEnabled(not busy)
        if busy:
            self.toasts.clear()  # messages about the previous attempt are stale now
        else:
            self.status_bar.set_spinning(False)
            self.activity_bar.stop()
            if self.status_bar.activity_busy:
                self.status_bar.clear_activity()
        self._refresh_actions()

    def show_message(self, text: Text, timeout_ms: int = 5000) -> None:
        """Short activity note in the status bar; 0 keeps it until the next message."""
        self.status_bar.set_activity(text, timeout_ms=timeout_ms)

    def show_activity(self, text: Text, percent: int | None = None) -> None:
        """An operation is running: spinner, stage text and the progress strip."""
        if percent is None:
            self.status_bar.set_activity(text, "busy")
        else:
            self.status_bar.set_activity(
                lambda: f"{resolve(text)} {formatting.percent(str(percent))}", "busy"
            )
        self.status_bar.set_spinning(True)
        self.activity_bar.start(percent)

    def show_result(
        self, text: Text, success: bool | None, tab: int | None = None, timeout_ms: int = 0
    ) -> None:
        """How the operation ended (None = stopped); a click opens ``tab`` of the bottom panel."""
        self.status_bar.set_spinning(False)
        self.activity_bar.stop()
        state = "" if success is None else "ok" if success else "error"
        self.status_bar.set_activity(text, state, tab, timeout_ms)

    # --- bottom tab badges -----------------------------------------------------------------

    def notify_tab(self, index: int, error: bool = False) -> None:
        """Mark a bottom tab the user is not looking at: something new is there."""
        self.bottom_panel.notify(index, error)

    def tab_badge(self, index: int) -> bool | None:
        """None = no badge, otherwise whether the badge marks an error."""
        return self.bottom_panel.badge(index)

    def set_tools_status(self, text: Text, ok: bool) -> None:
        self.status_bar.set_tools_status(text, ok)

    def set_connection(self, name: str | None, method: UploadMethod | None = None) -> None:
        """Upload target shown in the status bar ("ST-Link"), or None; ``method`` is how it
        flashes, for the wiring shown in the "Target" panel."""
        self.status_bar.set_connection(name)
        self.target_view.set_probe(name)
        self.target_view.set_upload_method(method if name is not None else None)

    def show_device_menu(self) -> None:
        """Open the device menu of the toolbar (deferred: the popup runs its own event loop)."""
        QTimer.singleShot(0, self.toolbar.show_port_menu)

    def set_problem_counts(self, errors: int, warnings: int) -> None:
        self.status_bar.set_problem_counts(errors, warnings)
        self.bottom_panel.set_problem_count(errors + warnings)

    def show_bottom_tab(self, index: int) -> None:
        self.bottom_panel.setVisible(True)
        self.actions_by_name["toggle_bottom"].setChecked(True)
        self.bottom_panel.show_tab(index)

    def show_output(self) -> None:
        self.show_bottom_tab(BUILD_TAB)

    def show_flash_log(self) -> None:
        self.show_bottom_tab(FLASH_TAB)

    def show_uart(self) -> None:
        self.show_bottom_tab(UART_TAB)

    def show_problems(self) -> None:
        self.show_bottom_tab(PROBLEMS_TAB)

    def go_to_problem(self, step: int) -> None:
        """F8 / Shift+F8: open the next / previous problem location."""
        if not self.problems_panel.go_to(step):
            self.show_message(_("Проблем немає"))

    def focus_file_tree(self) -> None:
        if self.current_screen is not Screen.EDITOR:
            return
        if not self.project_panel.isVisible():
            self.actions_by_name["toggle_project"].trigger()
        self.file_tree.setFocus()

    def set_cursor_position(self, line: int, column: int) -> None:
        self._cursor_line = line
        self.status_bar.set_cursor_position(line, column)
        self.status_bar.show_cursor_position(
            self.current_screen is Screen.EDITOR and self.editor_tabs.is_editing
        )

    def shortcut_groups(self) -> list[tuple[str, list[tuple[str, str]]]]:
        """Every menu command with a shortcut, by menu, plus the editor and terminal keys."""
        groups: list[tuple[str, list[tuple[str, str]]]] = []
        for menu_action in self.menu_bar.actions():
            menu = menu_action.menu()
            if not isinstance(menu, QMenu):
                continue
            rows = [
                (action.text().replace("…", ""), native_shortcut(action.shortcut()))
                for action in menu.actions()
                if not action.isSeparator() and not action.shortcut().isEmpty()
            ]
            if rows:
                groups.append((menu.title(), rows))
        for title, keys in ((_("Редактор"), EDITOR_SHORTCUTS), (_("Термінал"), TERMINAL_SHORTCUTS)):
            groups.append((title, [(_(text), shortcut) for text, shortcut in keys]))
        return groups

    def start_first_run_tour(self) -> TipTour:
        """Three tips after the first project is created: device, upload, UART output."""

        def uart_tab() -> QRect:
            return self.bottom_panel.tab_rect(UART_TAB, self)

        tour = TipTour(
            self,
            [
                Tip(
                    N_("Виберіть пристрій"),
                    N_(
                        "Підключіть ST-Link або USB-TTL адаптер і виберіть його тут — "
                        "через нього піде прошивка."
                    ),
                    lambda: widget_rect(self.toolbar.connection_button, self),
                ),
                Tip(
                    N_("Зібрати й прошити"),
                    lambda: _(
                        "Одна кнопка: збірка, прошивання й запуск програми на платі ({shortcut})."
                    ).format(shortcut=native_shortcut("Ctrl+U")),
                    lambda: widget_rect(self.toolbar.upload_button, self),
                ),
                Tip(
                    N_("Вивід плати — у вкладці UART"),
                    N_(
                        "Те, що програма надсилає через UART (як приклад Serial Hello), "
                        "з'являється тут."
                    ),
                    uart_tab,
                    before=lambda: self.bottom_panel.setVisible(True),
                ),
            ],
        )
        self.tour = tour
        tour.start()
        return tour

    def show_help(self, article_id: str | None = None) -> None:
        """Help → the articles, at ``article_id`` (e.g. "stlink") or at the first one."""
        if self.help_dialog is not None and self.help_dialog.isVisible():
            if article_id:
                self.help_dialog.show_article(article_id)
            self.help_dialog.raise_()
            return
        dialog = HelpDialog(self, article_id)
        self.help_dialog = dialog
        dialog.finished.connect(lambda _code: self._forget_help(dialog))
        self._open_once(dialog)

    def _forget_help(self, dialog: HelpDialog) -> None:
        if self.help_dialog is dialog:
            self.help_dialog = None

    def show_shortcuts(self) -> None:
        self._open_once(ShortcutsDialog(self.shortcut_groups(), self))

    def show_about(self) -> None:
        self._open_once(AboutDialog(self._app_name, self._version, self))

    @staticmethod
    def _open_once(dialog: QDialog) -> None:
        """A dialog made anew each time it is asked for: freed once closed, not kept."""
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()

    # --- dialogs (thin wrappers so controllers stay testable) ------------------------------

    def ask_project_directory(self, start: Path | None = None) -> Path | None:
        chosen = QFileDialog.getExistingDirectory(
            self, _("Відкрити проєкт"), str(start or Path.home())
        )
        return Path(chosen) if chosen else None

    def ask_directory(self, title: str, start: Path) -> Path | None:
        parent = self.settings_dialog if self.settings_dialog.isVisible() else self
        chosen = QFileDialog.getExistingDirectory(parent, title, str(start))
        return Path(chosen) if chosen else None

    def ask_save_file(self, title: str, start: Path, file_filter: str = "") -> Path | None:
        chosen, _selected = QFileDialog.getSaveFileName(self, title, str(start), file_filter)
        return Path(chosen) if chosen else None

    def ask_text(self, title: str, label: str, text: str = "") -> str | None:
        value, ok = QInputDialog.getText(self, title, label, text=text)
        return value.strip() if ok and value.strip() else None

    def ask_confirm(self, title: str, text: str, confirm_text: str, details: str = "") -> bool:
        """Ask before something that cannot be undone from inside the app."""
        box = QMessageBox(QMessageBox.Icon.Warning, title, "", parent=self)
        box.setText(text)
        box.setInformativeText(details)
        confirm = box.addButton(confirm_text, QMessageBox.ButtonRole.DestructiveRole)
        palette.set_button_role(confirm, "danger")
        cancel = box.addButton(_("Скасувати"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is confirm

    def ask_board(
        self,
        message: str,
        boards: Iterable[BoardDefinition],
        chips: Mapping[str, ChipDefinition],
        search: SearchFunction | None = None,
    ) -> str | None:
        dialog = BoardChooserDialog(message, boards, chips, search, self)
        return dialog.board_id if dialog.exec() == BoardChooserDialog.DialogCode.Accepted else None

    def ask_save_changes(self, file_names: Iterable[str]) -> SaveChoice:
        names = "\n".join(f"• {name}" for name in file_names)
        box = QMessageBox(QMessageBox.Icon.Warning, _("Незбережені зміни"), "", parent=self)
        live(box.setText, N_("Зберегти зміни перед закриттям?"))
        box.setInformativeText(names)
        save = box.addButton(_("Зберегти"), QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton(_("Не зберігати"), QMessageBox.ButtonRole.DestructiveRole)
        palette.set_button_role(save, "primary")
        palette.set_button_role(discard, "danger")
        box.addButton(_("Скасувати"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return SaveChoice.SAVE
        if clicked is discard:
            return SaveChoice.DISCARD
        return SaveChoice.CANCEL

    def ask_boot_mode(self, port_text: str, tx_pin: str, rx_pin: str) -> tuple[bool, bool]:
        """Returns (start the upload, do not show this again)."""
        dialog = BootModeDialog(port_text, tx_pin, rx_pin, self)
        accepted = dialog.exec() == BootModeDialog.DialogCode.Accepted
        return accepted, dialog.dont_show.isChecked()

    def show_error(self, title: str, text: str) -> None:
        self.notify(title, text, ToastKind.ERROR)

    def notify(
        self,
        title: str,
        text: str = "",
        kind: ToastKind = ToastKind.INFO,
        action_text: str | None = None,
        action: Callable[[], None] | None = None,
    ) -> Toast:
        """Non-modal notification in the corner of the window, optionally with one action."""
        return self.toasts.show(title, text, kind, action_text, action)

    def reveal_in_file_manager(self, path: Path, select: bool = False) -> None:
        """Open the folder in the OS file manager; ``select`` highlights ``path`` inside its
        parent instead (where the platform can do that)."""
        if select and system.IS_MAC:
            QProcess.startDetached("open", ["-R", str(path)])
        elif select and system.IS_WINDOWS:
            QProcess.startDetached("explorer", [f"/select,{path}"])
        else:
            folder = path.parent if select and not path.is_dir() else path
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def open_terminal(self, folder: Path) -> None:
        """Open the operating system's terminal in ``folder``."""
        if system.IS_MAC:
            started = QProcess.startDetached("open", ["-a", "Terminal", str(folder)])
        elif system.IS_WINDOWS:
            started = QProcess.startDetached("cmd", ["/c", "start", "cmd"], str(folder))
        else:
            started = QProcess.startDetached("x-terminal-emulator", [], str(folder))
        if not (started[0] if isinstance(started, tuple) else started):
            self.show_error(_("Термінал"), _("Не вдалося відкрити системний термінал."))

    def center_on_screen(self) -> None:
        """In the middle of the screen's free area, no larger than it."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        free = screen.availableGeometry()
        size = self.size().boundedTo(free.size())
        self.resize(size)
        self.move(free.center() - QRect(QPoint(0, 0), size).center())

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._in_title_bar and not self._title_bar_made:
            self._title_bar_made = True
            make_unified_title_bar(self)
            handle = self.windowHandle()
            if handle is not None:
                handle.safeAreaMarginsChanged.connect(lambda _m: self._fit_title_bar())
            self._fit_title_bar()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if self._in_title_bar and event.type() == QEvent.Type.WindowStateChange:
            if self._title_bar_made:
                set_title_bar_toolbar_visible(self, not self.isFullScreen())
            self._fit_title_bar()

    def _fit_title_bar(self) -> None:
        handle = self.windowHandle()
        if handle is not None:
            self.header.set_title_bar(
                handle.safeAreaMargins(), self.isFullScreen(), traffic_lights_end(self)
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.confirm_close is not None and not self.confirm_close():
            event.ignore()
            return
        super().closeEvent(event)

    @property
    def version_text(self) -> str:
        return self.status_bar.version_label.text()
