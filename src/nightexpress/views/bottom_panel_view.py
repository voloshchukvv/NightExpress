"""The bottom panel: problems, build and flash logs, debugger, UART, RTT and the terminal.

Owns its seven tabs, the badges that mark news on a tab the user is not looking at, and the log
toolbar (search, copy, clear) at the right end of the tab row. A double click on the tab row
asks the window to give the panel the whole height (``maximize_toggled``): hiding the editor is
the window's business.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QTabWidget, QVBoxLayout, QWidget

from nightexpress.i18n import N_, _, live
from nightexpress.views.icons import badged_icon, icon
from nightexpress.views.panels.debug_panel import DebugPanel
from nightexpress.views.panels.log_toolbar import LogToolbar
from nightexpress.views.panels.output_panel import OutputPanel
from nightexpress.views.panels.problems_panel import ProblemsPanel
from nightexpress.views.panels.rtt_panel import RttPanel
from nightexpress.views.panels.terminal_panel import TerminalView
from nightexpress.views.panels.uart_panel import UartPanel
from nightexpress.views.theme import palette

PROBLEMS_TAB, BUILD_TAB, FLASH_TAB, DEBUG_TAB, UART_TAB, RTT_TAB, TERMINAL_TAB = range(7)
# How the bottom tabs are remembered between runs (by name: indexes move when a tab is added).
TAB_NAMES = ("problems", "build", "flash", "debug", "uart", "rtt", "terminal")
# The tabs before the RTT tab existed, for layouts saved by index.
LEGACY_TABS = (PROBLEMS_TAB, BUILD_TAB, FLASH_TAB, UART_TAB, TERMINAL_TAB)
TAB_ICONS = (
    "triangle-alert",
    "hammer",
    "download",
    "bug",
    "square-terminal",
    "file-text",
    "terminal",
)


class BottomPanelView(QFrame):
    current_changed = Signal(int)  # the tab index
    maximize_toggled = Signal()  # double click on the tab row
    message = Signal(str)  # a short note for the status bar

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.problems_panel = ProblemsPanel(self)
        self.output_panel = OutputPanel(self)
        self.flash_panel = OutputPanel(self)
        self.uart_panel = UartPanel(self)
        self.rtt_panel = RttPanel(self)
        self.debug_panel = DebugPanel(self)
        self.terminal_panel = TerminalView(self)

        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("bottomTabs")
        self.tabs.setDocumentMode(True)
        # macOS draws a light "base" line along a document-mode tab bar (and again, at another
        # height, behind the corner toolbar); the design has only the pane's own top border.
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.setIconSize(QSize(16, 16))
        for widget, title in (
            (self.problems_panel, N_("Проблеми")),
            (self.output_panel, N_("Збірка")),
            (self.flash_panel, N_("Прошивання")),
            (self.debug_panel, N_("Налагодження")),
            (self.uart_panel, "UART"),
            (self.rtt_panel, "RTT"),
            (self.terminal_panel, N_("Термінал")),
        ):
            index = self.tabs.addTab(
                widget, icon(TAB_ICONS[self.tabs.count()], palette.TEXT_MUTED), ""
            )
            live(self.tabs.setTabText, title, index)
        self.tabs.setCurrentIndex(BUILD_TAB)
        self._badges: dict[int, bool] = {}  # tab index -> is it an error
        self.tabs.currentChanged.connect(self._clear_badge)
        self.tabs.currentChanged.connect(self.current_changed)

        self._logs = {
            BUILD_TAB: self.output_panel,
            FLASH_TAB: self.flash_panel,
            UART_TAB: self.uart_panel.output,
            RTT_TAB: self.rtt_panel.output,
        }
        self.log_toolbar = LogToolbar(self.tabs)
        self.log_toolbar.clear_requested.connect(self.clear_current_log)
        self.log_toolbar.copied.connect(lambda: self.message.emit(_("Журнал скопійовано")))
        # Not a corner widget: the macOS style shifts corner widgets ~13 px down, below the tab
        # titles. The toolbar sits on the right end of the tab row, placed by _place_log_toolbar.
        self.tabs.installEventFilter(self)
        self.log_toolbar.installEventFilter(self)
        self.tabs.currentChanged.connect(self._retarget_log_toolbar)
        self._retarget_log_toolbar(self.tabs.currentIndex())
        for log in self._logs.values():
            find = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), log)
            find.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            find.activated.connect(self.log_toolbar.open_search)
        # A double click on the tab row gives the panel the whole height (and back).
        self.tabs.tabBar().installEventFilter(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.addWidget(self.tabs)

    # --- tabs ----------------------------------------------------------------------------------

    @property
    def current_tab(self) -> int:
        return self.tabs.currentIndex()

    def show_tab(self, index: int) -> None:
        self.tabs.setCurrentIndex(index)
        self._clear_badge(index)

    def current_tab_name(self) -> str:
        return TAB_NAMES[self.tabs.currentIndex()]

    def select_tab_name(self, value: object) -> None:
        """Select a tab remembered by name, or by its index in an older layout; else nothing."""
        if isinstance(value, str) and value in TAB_NAMES:
            self.tabs.setCurrentIndex(TAB_NAMES.index(value))
        elif isinstance(value, int) and 0 <= value < len(LEGACY_TABS):
            self.tabs.setCurrentIndex(LEGACY_TABS[value])

    def tab_rect(self, index: int, relative_to: QWidget) -> QRect:
        """Where a tab's title is, in the coordinates of ``relative_to`` (for the tips)."""
        bar = self.tabs.tabBar()
        rect = bar.tabRect(index)
        return QRect(bar.mapTo(relative_to, rect.topLeft()), rect.size())

    def set_problem_count(self, total: int) -> None:
        live(
            self.tabs.setTabText,
            lambda: _("Проблеми ({count})").format(count=total) if total else _("Проблеми"),
            PROBLEMS_TAB,
        )

    # --- badges --------------------------------------------------------------------------------

    def notify(self, index: int, error: bool = False) -> None:
        """Mark a tab the user is not looking at: something new is there."""
        if self.isVisible() and self.tabs.currentIndex() == index:
            return
        self._badges[index] = error
        self.tabs.setTabIcon(
            index,
            badged_icon(
                TAB_ICONS[index],
                palette.TEXT_MUTED,
                palette.ERROR if error else palette.ACCENT_BRIGHT,
            ),
        )

    def badge(self, index: int) -> bool | None:
        """None = no badge, otherwise whether the badge marks an error."""
        return self._badges.get(index)

    def _clear_badge(self, index: int) -> None:
        if self._badges.pop(index, None) is not None:
            self.tabs.setTabIcon(index, icon(TAB_ICONS[index], palette.TEXT_MUTED))

    # --- the log toolbar -----------------------------------------------------------------------

    def _retarget_log_toolbar(self, index: int) -> None:
        tool_targets = {PROBLEMS_TAB: self.problems_panel, TERMINAL_TAB: self.terminal_panel}
        self.log_toolbar.set_target(self._logs.get(index) or tool_targets.get(index))

    def clear_current_log(self) -> None:
        index = self.tabs.currentIndex()
        if index == UART_TAB:
            self.uart_panel.clear_requested.emit()  # the monitor model owns that text
            self.uart_panel.clear_output()
        elif index == TERMINAL_TAB:
            self.terminal_panel.clear()
        elif index in self._logs:
            self._logs[index].clear()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        kind = event.type()
        if watched is self.tabs.tabBar() and kind is QEvent.Type.MouseButtonDblClick:
            self.maximize_toggled.emit()
            return True
        if (watched is self.tabs and kind in (QEvent.Type.Resize, QEvent.Type.Show)) or (
            watched is self.log_toolbar and kind is QEvent.Type.LayoutRequest  # search opened
        ):
            self._place_log_toolbar()
        return super().eventFilter(watched, event)

    def _place_log_toolbar(self) -> None:
        """Right end of the tab row, vertically centred on the tab titles."""
        tabs = self.tabs.tabBar()
        hint = self.log_toolbar.sizeHint()
        left = self.tabs.width() - hint.width()
        # In a narrow window the tabs give way (scroll buttons) instead of hiding under it.
        tabs.setMaximumWidth(max(left, 0))
        self.log_toolbar.setGeometry(left, 0, hint.width(), max(tabs.height(), hint.height()))
        self.log_toolbar.raise_()
