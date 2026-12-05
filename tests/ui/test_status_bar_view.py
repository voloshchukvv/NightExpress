"""StatusBarView on its own: clicks leave as signals, the bar follows the screen."""

from __future__ import annotations

import pytest

from nightexpress.views.status_bar_view import StatusBarView

pytestmark = pytest.mark.ui


@pytest.fixture
def bar(qtbot, dispose) -> StatusBarView:
    view = StatusBarView("NightExpress 0.1.0")
    dispose(view)
    view.show()
    return view


def test_start_screen_shows_version_and_tools_only(bar) -> None:
    bar.set_screen(editor=False, editing=False)
    assert bar.version_label.isVisible() and bar.tools_status.isVisible()
    assert not bar.activity_status.isVisible() and not bar.problems_status.isVisible()
    bar.set_screen(editor=True, editing=False)
    assert not bar.version_label.isVisible() and bar.connection_status.isVisible()


def test_cursor_is_shown_only_while_editing_and_known(bar) -> None:
    bar.set_screen(editor=True, editing=True)
    assert not bar.cursor_status.isVisible()  # no position yet
    bar.set_cursor_position(17, 9)
    bar.show_cursor_position(True)
    assert bar.cursor_status.isVisible() and "17" in bar.cursor_status.text()
    bar.show_cursor_position(False)
    assert not bar.cursor_status.isVisible()


def test_activity_with_a_tab_is_clickable_and_a_timeout_clears_it(qtbot, bar) -> None:
    bar.set_activity("Done", "ok", tab=3)
    with qtbot.waitSignal(bar.activity_clicked) as clicked:
        bar.activity_status.clicked.emit()
    assert clicked.args == [3]
    bar.set_activity("Building…", "busy")
    assert bar.activity_busy
    with qtbot.assertNotEmitted(bar.activity_clicked):
        bar.activity_status.clicked.emit()  # no tab: nothing to open
    bar.set_activity("Saved", timeout_ms=10)
    qtbot.waitUntil(lambda: bar.activity_status.text() == "")
    assert not bar.activity_busy


def test_problem_counts_and_connection(bar) -> None:
    bar.set_problem_counts(2, 1)
    assert "2" in bar.problems_status.text() and "1" in bar.problems_status.text()
    bar.set_connection("ST-Link")
    assert bar.connection_status.text() == "ST-Link"
    assert bar.connection_dot.property("connected") is True
    bar.set_connection(None)
    assert bar.connection_dot.property("connected") is False
