"""The window's status bar: Rust tools, the activity of the moment, cursor, device, problems.

Owns its widgets and their look; clicks leave as signals and MainWindow decides what they open.
The start screen shows a simpler bar (version and tools only).
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QStatusBar, QWidget

from nightexpress.i18n import N_, Text, _, live, ngettext
from nightexpress.views.theme import palette
from nightexpress.views.widgets import ClickableLabel, Separator, Spinner, icon_label, set_icon


def _repolish(widget: QWidget) -> None:
    """Re-apply the style sheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class StatusBarView(QStatusBar):
    tools_clicked = Signal()
    device_clicked = Signal()
    problems_clicked = Signal()
    cursor_clicked = Signal()  # "go to line"
    activity_clicked = Signal(int)  # the bottom tab with the details

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        """``title``: the application name and version shown on the start screen."""
        super().__init__(parent)
        self.setSizeGripEnabled(False)
        self._editor_screen = False
        self._tools_ok = True
        self._activity_tab: int | None = None
        self._activity_timer = QTimer(self, singleShot=True)
        self._activity_timer.timeout.connect(self.clear_activity)

        self.version_label = QLabel(title, self)
        self._version_separator = Separator(parent=self)
        self.tools_icon = icon_label("rust", 20, palette.TEXT, self)
        self.tools_status = ClickableLabel("", self)
        live(self.tools_status.setText, N_("Rust: перевірка…"))
        self.tools_status.set_clickable(True)
        live(self.tools_status.setToolTip, N_("Показати стан інструментів Rust"))
        self.tools_status.clicked.connect(self.tools_clicked)
        self.activity_spinner = Spinner(16, self)
        self.activity_status = ClickableLabel("", self)
        self.activity_status.setObjectName("activityStatus")
        self.activity_status.clicked.connect(self._on_activity_clicked)

        self.connection_icon = icon_label("link", 18, palette.TEXT_MUTED, self)
        self.connection_dot = QLabel("●", self)
        self.connection_dot.setObjectName("connectionDot")
        self.connection_status = ClickableLabel("—", self)
        self.connection_status.setObjectName("connectionStatus")
        self.connection_status.set_clickable(True)
        live(self.connection_status.setToolTip, N_("Вибрати пристрій для прошивання"))
        self.connection_status.clicked.connect(self.device_clicked)
        self._problems_separator = Separator(parent=self)
        self.problems_icon = icon_label("circle-check", 20, palette.SUCCESS, self)
        self.problems_status = ClickableLabel("", self)
        live(self.problems_status.setText, N_("0 помилок"))
        self.problems_status.set_clickable(True)
        live(self.problems_status.setToolTip, N_("Показати вкладку «Проблеми»"))
        self.problems_status.clicked.connect(self.problems_clicked)
        # "Ln 17, Col 9" of the active file; hidden while no file is open.
        self.cursor_status = ClickableLabel("", self)
        self.cursor_status.set_clickable(True)
        live(self.cursor_status.setToolTip, N_("Перейти до рядка…"))
        self.cursor_status.clicked.connect(self.cursor_clicked)
        self._cursor_separator = Separator(parent=self)

        left = QWidget(self)
        left_layout = QHBoxLayout(left)
        left_layout.setContentsMargins(10, 4, 0, 4)
        left_layout.setSpacing(10)
        for widget in (
            self.version_label,
            self._version_separator,
            self.tools_icon,
            self.tools_status,
        ):
            left_layout.addWidget(widget)
        self.addWidget(left)

        right = QWidget(self)
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 4, 10, 4)
        right_layout.setSpacing(10)
        right_layout.addWidget(self.activity_spinner)
        right_layout.addWidget(self.activity_status)
        right_layout.addSpacing(10)
        for widget in (
            self.cursor_status,
            self._cursor_separator,
            self.connection_icon,
            self.connection_dot,
            self.connection_status,
            self._problems_separator,
            self.problems_icon,
            self.problems_status,
        ):
            right_layout.addWidget(widget)
        self.addPermanentWidget(right)
        self.set_connection(None)
        self.show_cursor_position(False)

    # --- screens -----------------------------------------------------------------------------

    def set_screen(self, editor: bool, editing: bool) -> None:
        """The start screen shows the version and the tools; the editor everything else."""
        self._editor_screen = editor
        self.version_label.setVisible(not editor)
        self._version_separator.setVisible(not editor)
        for widget in (
            self.activity_spinner,
            self.activity_status,
            self.connection_icon,
            self.connection_dot,
            self.connection_status,
            self._problems_separator,
            self.problems_icon,
            self.problems_status,
        ):
            widget.setVisible(editor)
        self.show_cursor_position(editor and editing)
        self._refresh_tools_icon()

    # --- Rust tools --------------------------------------------------------------------------

    def set_tools_status(self, text: Text, ok: bool) -> None:
        live(self.tools_status.setText, text)
        self.tools_status.setProperty("state", "ok" if ok else "error")
        _repolish(self.tools_status)
        self._tools_ok = ok
        self._refresh_tools_icon()

    def _refresh_tools_icon(self) -> None:
        ok = self._tools_ok
        if self._editor_screen:
            set_icon(self.tools_icon, "rust", 20, palette.TEXT if ok else palette.ERROR)
        else:
            set_icon(self.tools_icon, "circle-check" if ok else "circle-x", 20,
                     palette.SUCCESS if ok else palette.ERROR)  # fmt: skip

    # --- activity ----------------------------------------------------------------------------

    @property
    def activity_busy(self) -> bool:
        return self.activity_status.property("state") == "busy"

    def set_activity(
        self, text: Text, state: str = "", tab: int | None = None, timeout_ms: int = 0
    ) -> None:
        """``text``: a marked text, a function that builds it, or a text shown as it is.

        ``state`` "busy", "ok", "error" or ""; a click opens ``tab``; ``timeout_ms`` > 0 clears
        the text after that time.
        """
        live(self.activity_status.setText, text)
        self.activity_status.setProperty("state", state)
        _repolish(self.activity_status)
        self._activity_tab = tab
        self.activity_status.set_clickable(tab is not None)
        live(
            self.activity_status.setToolTip,
            lambda: _("Показати подробиці") if tab is not None else "",
        )
        if timeout_ms > 0:
            self._activity_timer.start(timeout_ms)
        else:
            self._activity_timer.stop()

    def clear_activity(self) -> None:
        self.set_activity("")

    def set_spinning(self, spinning: bool) -> None:
        self.activity_spinner.set_spinning(spinning)

    def _on_activity_clicked(self) -> None:
        if self._activity_tab is not None:
            self.activity_clicked.emit(self._activity_tab)

    # --- cursor, device, problems --------------------------------------------------------------

    def set_cursor_position(self, line: int, column: int) -> None:
        live(
            self.cursor_status.setText,
            lambda: _("Ряд {line}, Стовп {column}").format(line=line, column=column),
        )

    def show_cursor_position(self, visible: bool) -> None:
        visible = visible and bool(self.cursor_status.text())
        self.cursor_status.setVisible(visible)
        self._cursor_separator.setVisible(visible)

    def set_connection(self, name: str | None) -> None:
        """The upload target ("ST-Link"), or None."""
        connected = name is not None
        live(self.connection_status.setText, lambda: name or _("не підключено"))
        self.connection_dot.setProperty("connected", connected)
        _repolish(self.connection_dot)
        set_icon(self.connection_icon, "link" if connected else "unlink", 18,
                 palette.SUCCESS if connected else palette.TEXT_MUTED)  # fmt: skip

    def set_problem_counts(self, errors: int, warnings: int) -> None:
        set_icon(self.problems_icon, "circle-x" if errors else "circle-check", 20,
                 palette.ERROR if errors else palette.SUCCESS)  # fmt: skip

        def counts() -> str:
            if errors:
                text = ngettext("{count} помилка", "{count} помилок", errors).format(count=errors)
            else:
                text = _("0 помилок")
            if warnings:
                text += ", " + ngettext(
                    "{count} попередження", "{count} попереджень", warnings
                ).format(count=warnings)
            return text

        live(self.problems_status.setText, counts)
