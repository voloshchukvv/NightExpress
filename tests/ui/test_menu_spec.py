"""The menu table (views/menu_spec.py) and the window it is built into agree."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Signal
from PySide6.QtGui import QKeySequence

from nightexpress.views.editor.monaco_editor import COMMANDS
from nightexpress.views.main_window import MainWindow
from nightexpress.views.menu_spec import MENUS, Item, items

pytestmark = pytest.mark.ui


@pytest.fixture
def window(dispose) -> MainWindow:
    w = MainWindow("NightExpress", "0.1.0")
    dispose(w)
    return w


def test_every_item_has_a_unique_key_and_exactly_one_target() -> None:
    keys = [item.key for item in items()]
    assert len(keys) == len(set(keys))
    with pytest.raises(ValueError, match="exactly one target"):
        Item("broken", "Broken", command="save", signal="save_requested")


def test_no_two_actions_share_a_key_combination(window) -> None:
    seen: dict[str, str] = {}
    for key, action in window.actions_by_name.items():
        for shortcut in action.shortcuts():
            text = shortcut.toString(QKeySequence.SequenceFormat.PortableText)
            assert text not in seen, f"{text}: {seen.get(text)} and {key}"
            seen[text] = key


def test_every_target_exists_on_the_window(window) -> None:
    handled = window._command_handlers()
    for item in items():
        if item.command is not None:
            assert item.command in handled, item.key
        if item.signal is not None:
            assert isinstance(getattr(type(window), item.signal, None), Signal), item.key
        if item.slot is not None:
            assert callable(getattr(window, item.slot, None)), item.key


def test_every_editor_command_has_a_handler(window) -> None:
    """Monaco forwards these keys as commands: none may fall through silently."""
    assert set(COMMANDS) <= set(window._command_handlers())


def test_window_keeps_every_action_and_menu(window) -> None:
    assert list(window.actions_by_name) == [item.key for item in items()]
    titles = [action.text() for action in window.menu_bar.actions() if action.menu()]
    assert len(titles) == len(MENUS)
    for menu in MENUS:
        if menu.attr is not None:
            assert getattr(window, menu.attr).menuAction() in window.menu_bar.actions()


def test_hidden_on_the_start_screen_are_the_editor_menus(window) -> None:
    from nightexpress.models.state import Screen

    window.set_screen(Screen.WELCOME)
    visible = [a.text() for a in window.menu_bar.actions() if a.menu() and a.isVisible()]
    assert visible == ["Файл", "Довідка"]
