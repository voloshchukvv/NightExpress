"""Top row of the window: app logo, name and the menu bar.

On macOS the row is the window's title bar: the menus go to the system menu bar at the top of
the screen, and the logo and name stand next to the traffic lights (``in_title_bar``).
"""

from __future__ import annotations

from PySide6.QtCore import QMargins, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenuBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nightexpress.i18n import _, live
from nightexpress.views.theme import palette
from nightexpress.views.welcome_view import PAGE_MARGINS, SIDEBAR_WIDTH
from nightexpress.views.widgets import Separator, icon_label

DIVIDER_HEIGHT = 18  # a short stroke between the name and the menus
MARGIN = 6  # above and below the name and the menus
# QMenuBar starts its first title this far from its own left edge (item padding + style margin).
MENU_TEXT_INSET = 18
# In the macOS title bar: the logo starts this far right of the traffic lights; they end at
# about 62 pt in the plain 28 pt bar (used until the window says otherwise: its safe area).
LOGO_GAP = 16
TRAFFIC_LIGHTS_INSET = 78
TITLE_BAR_HEIGHT = 28
# In full screen the traffic lights are hidden with the title bar: the logo goes near the edge,
# above the toolbar's first field, in a row with some room above and below it.
FULL_SCREEN_INSET = 10
FULL_SCREEN_HEIGHT = 44


class HeaderBar(QWidget):
    """Logo, name and menus on the window's own colour, with no line under them.

    Above the start screen's sidebar the name block becomes the top of that column
    (``set_above_sidebar``); in the editor a short divider stands between the name and the menus.
    """

    def __init__(
        self,
        app_name: str,
        menu_bar: QMenuBar,
        parent: QWidget | None = None,
        in_title_bar: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("headerBar")
        self.in_title_bar = in_title_bar
        # In the window on Windows and Linux; in the system menu bar on macOS, where the row is
        # the title bar.
        menu_bar.setNativeMenuBar(in_title_bar)
        self.menu_bar = menu_bar
        # Logo and name are as wide as the start screen's sidebar below them; the block's last
        # pixel column (the divider, or the column's edge) is right above the sidebar's edge.
        self.brand = QWidget(self)
        self.brand.setObjectName("headerBrand")
        # Only then does a plain widget draw its style-sheet border, not just the background.
        self.brand.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.brand.setMinimumWidth(SIDEBAR_WIDTH)
        self.home_button = QToolButton(self.brand)
        self.home_button.setObjectName("headerHome")
        live(
            self.home_button.setAccessibleName,
            lambda: _("{app} — Початковий екран").format(app=app_name),
        )
        self.home_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        title = QLabel(app_name, self.home_button)
        title.setObjectName("appTitle")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        home_layout = QHBoxLayout(self.home_button)
        home_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        home_layout.setContentsMargins(6, 0, 6, 0)
        home_layout.setSpacing(12)
        home_layout.addWidget(icon_label("cpu", 26, palette.ACCENT_BRIGHT, self.home_button))
        home_layout.addWidget(title)

        self.divider = Separator(parent=self.brand)
        self.divider.setFixedHeight(DIVIDER_HEIGHT)
        brand_layout = QHBoxLayout(self.brand)
        self._brand_layout = brand_layout
        brand_layout.setContentsMargins(10, MARGIN, 0, MARGIN)
        brand_layout.setSpacing(12)
        brand_layout.addWidget(self.home_button)
        brand_layout.addStretch(1)
        brand_layout.addWidget(self.divider, 0, Qt.AlignmentFlag.AlignVCenter)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 16, 0)
        layout.setSpacing(0)
        layout.addWidget(self.brand)
        if in_title_bar:
            self.divider.hide()  # nothing to divide: the menus are not in the row
            layout.addStretch(1)
            self.set_title_bar(QMargins(0, TITLE_BAR_HEIGHT, 0, 0), full_screen=False)
            self.set_above_sidebar(False)
            return
        # The first menu's text starts where the text of the pages below starts.
        layout.addSpacing(PAGE_MARGINS[0] - MENU_TEXT_INSET)
        # The menus set the height of the bar.
        menus = QVBoxLayout()
        menus.setContentsMargins(0, MARGIN, 0, MARGIN)
        menus.addWidget(menu_bar)
        layout.addLayout(menus)
        layout.addStretch(1)
        self.set_above_sidebar(False)

    def set_above_sidebar(self, above: bool) -> None:
        """Whether the sidebar is below (the start screen): the name block then takes its fill
        and its edge, so the column runs from the top of the window to the bottom."""
        self.brand.setProperty("column", above)
        self.home_button.setEnabled(not above)
        # In the macOS title bar the traffic lights leave no room for the logo and name above the
        # sidebar, which shows them itself right below: the column stays as wide as the sidebar.
        self.home_button.setVisible(not (above and self.in_title_bar))
        cursor = Qt.CursorShape.ArrowCursor if above else Qt.CursorShape.PointingHandCursor
        self.home_button.setCursor(cursor)
        live(self.home_button.setToolTip, lambda: "" if above else _("Початковий екран"))
        self.divider.setVisible(not above and not self.in_title_bar)
        style = self.brand.style()
        style.unpolish(self.brand)
        style.polish(self.brand)
        self.brand.update()

    # --- macOS: the row is the title bar ----------------------------------------------------

    def set_title_bar(
        self, safe_area: QMargins, full_screen: bool, lights_end: float | None = None
    ) -> None:
        """Fit the row to the title bar: as high as the window's safe area at the top, the logo
        right of the traffic lights (``lights_end``: where they end, if known), or near the edge
        in full screen, where they are hidden."""
        height = safe_area.top() or TITLE_BAR_HEIGHT
        if full_screen:
            height = FULL_SCREEN_HEIGHT
            inset = FULL_SCREEN_INSET
        elif lights_end is not None:
            inset = round(lights_end) + LOGO_GAP
        else:
            inset = TRAFFIC_LIGHTS_INSET
        self._brand_layout.setContentsMargins(inset, 0, 0, 0)
        self.setFixedHeight(height)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # The row covers the title bar, so it moves the window as the title bar would.
        window = self.window().windowHandle()
        if self.in_title_bar and event.button() == Qt.MouseButton.LeftButton and window:
            window.startSystemMove()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self.in_title_bar and event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            window.showNormal() if window.isMaximized() else window.showMaximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
