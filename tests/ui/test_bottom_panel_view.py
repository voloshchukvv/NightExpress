"""BottomPanelView on its own: tabs, badges, the remembered tab and the maximize gesture."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt

from nightexpress.views.bottom_panel_view import (
    BUILD_TAB,
    FLASH_TAB,
    PROBLEMS_TAB,
    RTT_TAB,
    TAB_NAMES,
    TERMINAL_TAB,
    UART_TAB,
    BottomPanelView,
)

pytestmark = pytest.mark.ui


@pytest.fixture
def panel(qtbot, dispose) -> BottomPanelView:
    view = BottomPanelView()
    dispose(view)
    view.resize(900, 300)
    view.show()
    qtbot.waitExposed(view)
    return view


def test_seven_tabs_open_on_the_build_log(panel) -> None:
    assert panel.tabs.count() == len(TAB_NAMES) == 7
    assert panel.current_tab == BUILD_TAB and panel.current_tab_name() == "build"
    assert panel.tabs.widget(UART_TAB) is panel.uart_panel


def test_badge_marks_news_on_another_tab_until_it_is_shown(panel) -> None:
    panel.notify(BUILD_TAB)  # the tab on screen: nothing to mark
    assert panel.badge(BUILD_TAB) is None
    panel.notify(FLASH_TAB, error=True)
    panel.notify(UART_TAB)
    assert panel.badge(FLASH_TAB) is True and panel.badge(UART_TAB) is False
    panel.show_tab(FLASH_TAB)
    assert panel.badge(FLASH_TAB) is None and panel.current_tab == FLASH_TAB
    panel.tabs.setCurrentIndex(UART_TAB)  # a click on the tab clears it too
    assert panel.badge(UART_TAB) is None


def test_hidden_panel_marks_even_the_current_tab(panel) -> None:
    panel.hide()
    panel.notify(BUILD_TAB)
    assert panel.badge(BUILD_TAB) is False


@pytest.mark.parametrize(
    ("value", "expected"),
    [("rtt", RTT_TAB), ("terminal", TERMINAL_TAB), (3, UART_TAB), (4, TERMINAL_TAB)],
)
def test_remembered_tab_by_name_or_by_an_older_index(panel, value, expected) -> None:
    panel.select_tab_name(value)
    assert panel.current_tab == expected


@pytest.mark.parametrize("value", ["gone", 9, -1, None, True])
def test_unknown_remembered_tab_keeps_the_current_one(panel, value) -> None:
    panel.select_tab_name(value)
    assert panel.current_tab == BUILD_TAB


def test_problem_count_in_the_tab_title(panel) -> None:
    panel.set_problem_count(3)
    assert panel.tabs.tabText(PROBLEMS_TAB) == "Проблеми (3)"
    panel.set_problem_count(0)
    assert panel.tabs.tabText(PROBLEMS_TAB) == "Проблеми"


def test_double_click_on_the_tab_row_asks_to_maximize(qtbot, panel) -> None:
    bar = panel.tabs.tabBar()
    with qtbot.waitSignal(panel.maximize_toggled):
        qtbot.mouseDClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(10, bar.height() // 2))


def test_clear_empties_the_log_on_screen_only(panel) -> None:
    panel.output_panel.append_line("build")
    panel.flash_panel.append_line("flash")
    panel.clear_current_log()
    assert panel.output_panel.toPlainText() == ""
    assert "flash" in panel.flash_panel.toPlainText()


def test_log_toolbar_sits_at_the_right_end_of_the_tab_row(panel) -> None:
    toolbar = panel.log_toolbar
    assert toolbar.geometry().right() == panel.tabs.width() - 1
    assert panel.tabs.tabBar().maximumWidth() <= toolbar.x()


def test_tab_copied_message(qtbot, panel) -> None:
    with qtbot.waitSignal(panel.message) as note:
        panel.log_toolbar.copied.emit()
    assert note.args == ["Журнал скопійовано"]
