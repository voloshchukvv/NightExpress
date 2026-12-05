"""The menu bar as data: every menu, its items, their keys and what each one does.

MainWindow builds the menus from this table (``_build_menus``) and keeps each action under its
``key`` in ``actions_by_name``. An item does one of:

- ``command``: goes through ``MainWindow._command``, like the same key pressed inside the editor
  (debounced, and refused during a debug session when it needs the probe);
- ``signal``: emits that MainWindow signal, with ``args``;
- ``slot``: calls that MainWindow method, with ``args``;
- ``editor``: runs a Monaco action in the active tab (the Edit menu);
- ``toggle``: a checkable panel switch, handled by ``MainWindow._toggle_panel``.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QAction, QKeySequence

from nightexpress import system
from nightexpress.i18n import N_, Text, pgettext
from nightexpress.views.bottom_panel_view import (
    BUILD_TAB,
    FLASH_TAB,
    PROBLEMS_TAB,
    RTT_TAB,
    TERMINAL_TAB,
    UART_TAB,
)
from nightexpress.views.editor.monaco_editor import EditorAction

Shortcut = str | QKeySequence.StandardKey
# Control+Tab on every platform: Qt calls the macOS Control key "Meta".
NEXT_TAB_SHORTCUT = "Meta+Tab" if system.IS_MAC else "Ctrl+Tab"


@dataclass(frozen=True)
class Item:
    key: str
    text: Text
    shortcuts: tuple[Shortcut, ...] = ()
    command: str | None = None
    signal: str | None = None
    slot: str | None = None
    editor: EditorAction | None = None
    toggle: bool = False
    args: tuple[object, ...] = ()
    role: QAction.MenuRole | None = None
    visible: bool = True

    def __post_init__(self) -> None:
        targets = [self.command, self.signal, self.slot, self.editor, self.toggle or None]
        if sum(target is not None for target in targets) != 1:
            raise ValueError(f"menu item {self.key!r} needs exactly one target")


@dataclass(frozen=True)
class Submenu:
    attr: str  # the MainWindow attribute that keeps it (filled at runtime)
    title: Text
    tooltips: bool = False


SEPARATOR = None
Entry = Item | Submenu | None


@dataclass(frozen=True)
class Menu:
    title: Text
    items: tuple[Entry, ...]
    attr: str | None = None  # the MainWindow attribute that keeps it
    tooltips: bool = False
    editor_only: bool = False  # hidden on the start screen


def _edit(action: EditorAction, text: Text) -> Item:
    # No shortcuts: Monaco handles the editing keys itself when it has focus.
    return Item(f"edit:{action.name.lower()}", text, editor=action)


MENUS: tuple[Menu, ...] = (
    Menu(
        N_("Файл"),
        (
            Item("new", N_("Новий проєкт…"), (QKeySequence.StandardKey.New,),
                 signal="new_project_requested"),
            Item("open", N_("Відкрити проєкт…"), (QKeySequence.StandardKey.Open,),
                 signal="open_project_requested"),
            Submenu("recent_menu", N_("Недавні проєкти")),
            Submenu("examples_menu", N_("Приклади"), tooltips=True),  # example descriptions
            SEPARATOR,
            Item("new_file", N_("Новий файл…"), signal="new_file_requested"),
            Item("quick_open", N_("Перейти до файлу…"), ("Ctrl+P",), command="quick_open"),
            Item("save", N_("Зберегти"), (QKeySequence.StandardKey.Save,), command="save"),
            Item("save_all", N_("Зберегти все"), ("Ctrl+Shift+S",), command="save_all"),
            Item("close_tab", N_("Закрити вкладку"), ("Ctrl+W",), command="close_tab"),
            Item("close_project", N_("Закрити проєкт"), signal="close_project_requested"),
            SEPARATOR,
            Item("settings", N_("Налаштування…"), ("Ctrl+,",), signal="settings_requested",
                 role=QAction.MenuRole.PreferencesRole),
            Item("quit", N_("Вихід"), (QKeySequence.StandardKey.Quit,), slot="close",
                 role=QAction.MenuRole.QuitRole),
        ),
    ),
    Menu(
        N_("Правка"),
        (
            _edit(EditorAction.UNDO, lambda: pgettext("undo", "Скасувати")),
            _edit(EditorAction.REDO, N_("Повторити")),
            SEPARATOR,
            _edit(EditorAction.CUT, N_("Вирізати")),
            _edit(EditorAction.COPY, N_("Копіювати")),
            _edit(EditorAction.PASTE, N_("Вставити")),
            _edit(EditorAction.SELECT_ALL, N_("Виділити все")),
            SEPARATOR,
            _edit(EditorAction.FIND, N_("Знайти…")),
            _edit(EditorAction.REPLACE, N_("Замінити…")),
            _edit(EditorAction.GO_TO_LINE, N_("Перейти до рядка…")),
            _edit(EditorAction.TOGGLE_COMMENT, N_("Закоментувати рядок")),
            SEPARATOR,
            _edit(EditorAction.COMMAND_PALETTE, N_("Палітра команд…")),
            SEPARATOR,
            Item("project_search", N_("Знайти в проєкті…"), ("Ctrl+Shift+F",),
                 command="project_search"),
            Item("project_replace", N_("Замінити в проєкті…"), ("Ctrl+Shift+H",),
                 command="project_replace"),
            # rustfmt, not Monaco: Monaco has no Rust formatter. The key reaches us from Monaco.
            Item("format", N_("Форматувати документ"), ("Shift+Alt+F",), command="format"),
        ),
        attr="edit_menu",
        editor_only=True,
    ),
    Menu(
        N_("Перегляд"),
        (
            Item("home", N_("Початковий екран"), signal="home_requested"),
            Item("focus_tree", N_("Перейти до дерева файлів"), ("Ctrl+1",), command="focus_tree"),
            SEPARATOR,
            Item("toggle_project", N_("Панель «Проєкт»"), toggle=True),
            Item("toggle_target", N_("Панель «Ціль»"), toggle=True),
            Item("toggle_bottom", N_("Нижня панель"), ("Ctrl+J",), toggle=True),
            SEPARATOR,
            Item("next_tab", N_("Наступна вкладка"), (NEXT_TAB_SHORTCUT,), command="next_tab"),
            Item("previous_tab", N_("Попередня вкладка"), (f"Shift+{NEXT_TAB_SHORTCUT}",),
                 command="previous_tab"),
            SEPARATOR,
            Item("show_problems", N_("Проблеми"), slot="show_bottom_tab", args=(PROBLEMS_TAB,)),
            Item("show_build", N_("Збірка"), slot="show_bottom_tab", args=(BUILD_TAB,)),
            Item("show_flash", N_("Прошивання"), slot="show_bottom_tab", args=(FLASH_TAB,)),
            Item("show_uart", "UART", slot="show_bottom_tab", args=(UART_TAB,)),
            Item("show_rtt", "RTT", slot="show_bottom_tab", args=(RTT_TAB,)),
            Item("show_terminal", N_("Термінал"), slot="show_bottom_tab", args=(TERMINAL_TAB,)),
            SEPARATOR,
            Item("next_problem", N_("Наступна проблема"), ("F8",), command="next_problem"),
            Item("previous_problem", N_("Попередня проблема"), ("Shift+F8",),
                 command="previous_problem"),
            SEPARATOR,
            # Cmd+= is what people press; Cmd++ (with Shift) and the keypad plus work too.
            Item("zoom_in", N_("Збільшити шрифт"), ("Ctrl+=", "Ctrl++"), command="zoom_in"),
            Item("zoom_out", N_("Зменшити шрифт"), ("Ctrl+-",), command="zoom_out"),
            Item("zoom_reset", N_("Звичайний розмір шрифту"), ("Ctrl+0",), command="zoom_reset"),
        ),
        attr="view_menu",
        editor_only=True,
    ),
    Menu(
        N_("Збірка"),
        (
            # Shown only while a Cargo workspace is open (MainWindow.set_workspace_package).
            Item("workspace_package", N_("Пакет workspace…"),
                 signal="workspace_package_requested", visible=False),
            Item("verify", N_("Зібрати"), ("Ctrl+B",), command="verify"),
            Item("upload", N_("Зібрати й прошити"), ("Ctrl+U",), command="upload"),
            Item("stop", N_("Зупинити"), ("Ctrl+.",), signal="stop_requested"),
            SEPARATOR,
            Item("clean", N_("Очистити збірку"), signal="clean_requested"),
            Item("change_board", N_("Змінити плату…"), signal="change_board_requested"),
            Item("add_module", N_("Додати модуль…"), signal="add_module_requested"),
            Item("reveal", N_("Відкрити теку проєкту"), signal="reveal_project_requested"),
            Item("external_terminal", N_("Відкрити в системному терміналі"),
                 signal="external_terminal_requested"),
        ),
        attr="build_menu",
        editor_only=True,
    ),
    Menu(
        N_("Налагодження"),
        (
            Item("debug_start", N_("Почати налагодження"), ("F5",), command="debug_start"),
            SEPARATOR,
            Item("debug_pause", N_("Пауза"), ("F6",), command="debug_pause"),
            Item("step_over", N_("Крок через рядок"), ("F10",), command="step_over"),
            Item("step_in", N_("Крок у функцію"), ("F11",), command="step_in"),
            Item("step_out", N_("Крок назовні"), ("Shift+F11",), command="step_out"),
            SEPARATOR,
            # Cmd+Shift+F5 on macOS.
            Item("debug_restart", N_("Перезапустити"), ("Ctrl+Shift+F5",),
                 command="debug_restart"),
            Item("debug_stop", N_("Зупинити налагодження"), ("Shift+F5",), command="debug_stop"),
            SEPARATOR,
            Item("toggle_breakpoint", N_("Поставити або зняти точку зупинки"), ("F9",),
                 command="toggle_breakpoint"),
            Item("clear_breakpoints", N_("Прибрати всі точки зупинки"),
                 signal="breakpoints_clear_requested"),
            SEPARATOR,
            Item("serial_monitor", N_("Монітор UART"), ("Ctrl+Shift+M",),
                 command="serial_monitor"),
        ),
        attr="debug_menu",
        tooltips=True,
        editor_only=True,
    ),
    Menu(
        N_("Довідка"),
        (
            Item("help", N_("Статті довідки…"), slot="show_help"),
            SEPARATOR,
            Item("help_stlink", N_("Як підключити ST-Link"), signal="help_requested",
                 args=("stlink",)),
            Item("help_usb_ttl", N_("Як підключити USB-TTL"), signal="help_requested",
                 args=("usb_ttl",)),
            Item("help_usb_dfu", N_("Як прошити через USB (DFU)"), signal="help_requested",
                 args=("usb_dfu",)),
            Item("shortcuts", N_("Гарячі клавіші"), slot="show_shortcuts"),
            Item("check_tools", N_("Перевірити інструменти Rust…"),
                 signal="tools_dialog_requested"),
            SEPARATOR,
            Item("about", N_("Про програму"), signal="about_requested",
                 role=QAction.MenuRole.AboutRole),
        ),
    ),
)  # fmt: skip


def items() -> list[Item]:
    """Every action of the menu bar, in menu order."""
    return [entry for menu in MENUS for entry in menu.items if isinstance(entry, Item)]
