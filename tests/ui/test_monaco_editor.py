"""MonacoEditor end to end: real QtWebEngine + Monaco, driven through its Python API."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from nightexpress.app import build_app
from nightexpress.models.entities import Diagnostic, DiagnosticLevel
from nightexpress.views.editor.monaco_editor import MonacoEditor, language_for, monaco_installed

pytestmark = [
    pytest.mark.ui,
    pytest.mark.usefixtures("no_debug_probes"),
    pytest.mark.skipif(not monaco_installed(), reason="run scripts/fetch_monaco.py first"),
]

READY_TIMEOUT = 20_000
MAIN = Path("/work/blink/src/main.rs")
CARGO = Path("/work/blink/Cargo.toml")
SOURCE = "fn main() {\n    let x = 1;\n}\n"


def dispose(qtbot, widget: MonacoEditor) -> None:
    """Delete the page before QtWebEngine's profile goes away at interpreter exit."""
    widget.close()
    widget.deleteLater()
    qtbot.wait(10)


@pytest.fixture
def editor(qtbot) -> Iterator[MonacoEditor]:
    widget = MonacoEditor()
    widget.resize(800, 500)
    widget.show()
    with qtbot.waitSignal(widget.ready, timeout=READY_TIMEOUT):
        pass
    yield widget
    dispose(qtbot, widget)


def js(qtbot, editor: MonacoEditor, script: str) -> Any:
    """Evaluate a JavaScript expression in the editor page and return its JSON value."""
    box: list[Any] = []
    editor._page.runJavaScript(f"JSON.stringify({script})", 0, box.append)
    qtbot.waitUntil(lambda: bool(box), timeout=5000)
    return json.loads(box[0])


def wait_js(qtbot, editor: MonacoEditor, script: str, expected: Any, timeout: int = 5000) -> None:
    """Poll a JavaScript expression until it equals ``expected``."""
    deadline = time.monotonic() + timeout / 1000
    value = js(qtbot, editor, script)
    while value != expected and time.monotonic() < deadline:
        qtbot.wait(50)
        value = js(qtbot, editor, script)
    assert value == expected


@pytest.mark.parametrize(
    ("name", "language"),
    [
        ("main.rs", "rust"),
        ("Cargo.toml", "toml"),
        ("README.md", "markdown"),
        ("memory.x", "plaintext"),
    ],
)
def test_language_for(name: str, language: str) -> None:
    assert language_for(Path(name)) == language


def test_loads_without_console_errors(editor: MonacoEditor) -> None:
    assert editor.is_ready
    assert [m for m in editor.console_messages if m[0] == "error"] == []


def test_incremental_edits_preserve_unicode_multicursor_and_undo(qtbot, editor: MonacoEditor):
    source = "// 😀 привіт\r\nlet a = 1;\r\nlet b = 2;\r\n"
    editor.open_document(MAIN, source)
    patches = []
    editor._bridge.content_patched.connect(lambda *args: patches.append(args))
    js(
        qtbot,
        editor,
        "(monaco.editor.getEditors()[0].getModel().pushEditOperations([], ["
        "{range:new monaco.Range(1,4,1,6),text:'🚀🚀'},"
        "{range:new monaco.Range(3,9,3,10),text:'😀'}], () => null), true)",
    )
    expected = "// 🚀🚀 привіт\r\nlet a = 1;\r\nlet b = 😀;\r\n"
    qtbot.waitUntil(lambda: editor.text(MAIN) == expected)
    assert len(patches) == 1 and len(patches[0][1]) == 2
    assert source not in json.dumps(patches)
    from nightexpress.views.editor.monaco_editor import EditorAction

    editor.trigger_action(EditorAction.UNDO)
    qtbot.waitUntil(lambda: editor.text(MAIN) == source)
    editor.trigger_action(EditorAction.REDO)
    qtbot.waitUntil(lambda: editor.text(MAIN) == expected)


def test_programmatic_replace_rejects_queued_old_edits_and_remains_undoable(qtbot, editor):
    source = "fn main() {}\n"
    editor.open_document(MAIN, source)
    js(qtbot, editor, "true")
    previous_revision = editor._revisions[MAIN]
    editor.replace_text(MAIN, "// replacement\n")
    editor._on_content_patched(
        str(MAIN), [{"offset": 0, "length": 0, "text": "stale"}], 2, previous_revision
    )
    assert editor.text(MAIN) == "// replacement\n"
    wait_js(qtbot, editor, "monaco.editor.getModels()[0].getValue()", "// replacement\n")
    from nightexpress.views.editor.monaco_editor import EditorAction

    editor.trigger_action(EditorAction.UNDO)
    qtbot.waitUntil(lambda: editor.text(MAIN) == source)


def test_large_document_sends_small_patch_instead_of_full_text(qtbot, editor):
    source = "// large file\n" * 80_000
    editor.open_document(MAIN, source)
    patches = []
    editor._bridge.content_patched.connect(lambda *args: patches.append(args))
    js(
        qtbot,
        editor,
        "(monaco.editor.getModels()[0].applyEdits("
        "[{range:new monaco.Range(1,1,1,1),text:'x'}]), true)",
    )
    qtbot.waitUntil(lambda: editor.text(MAIN) == "x" + source)
    assert len(json.dumps(patches)) < 300


def test_mixed_line_endings_are_synchronized_before_incremental_edit(qtbot, editor):
    editor.open_document(MAIN, "// first\r\n// second\n// third\r\n")
    normalized = js(qtbot, editor, "monaco.editor.getModels()[0].getValue()")
    qtbot.waitUntil(lambda: editor.text(MAIN) == normalized)
    js(
        qtbot,
        editor,
        "(monaco.editor.getModels()[0].applyEdits("
        "[{range:new monaco.Range(2,1,2,1),text:'x'}]), true)",
    )
    actual = js(qtbot, editor, "monaco.editor.getModels()[0].getValue()")
    qtbot.waitUntil(lambda: editor.text(MAIN) == actual)


def test_conditional_replace_checks_live_buffer_before_overwriting(qtbot, editor):
    editor.open_document(MAIN, SOURCE)
    js(qtbot, editor, "true")
    editor._bridge.blockSignals(True)
    js(
        qtbot,
        editor,
        "(monaco.editor.getModels()[0].applyEdits("
        "[{range:new monaco.Range(1,1,1,1),text:'// newest edit\\n'}]), true)",
    )
    qtbot.wait(30)
    editor._bridge.blockSignals(False)
    assert editor.text(MAIN) == SOURCE
    applied, seen = [], []
    # The live buffer must be known when `done` runs, not only after the bridge's
    # documentReset: here that message is held back while the replacement is answered.
    editor._bridge.blockSignals(True)
    editor.replace_text_if_unchanged(
        MAIN,
        SOURCE,
        "// replacement\n",
        lambda ok: (applied.append(ok), seen.append(editor.text(MAIN))),
    )
    qtbot.waitUntil(lambda: bool(applied))
    editor._bridge.blockSignals(False)
    assert applied == [False]
    assert seen == ["// newest edit\n" + SOURCE]
    assert editor.text(MAIN) == "// newest edit\n" + SOURCE


def test_changing_line_endings_keeps_incremental_offsets_in_sync(qtbot, editor):
    editor.open_document(MAIN, SOURCE.replace("\n", "\r\n"))
    js(qtbot, editor, "(monaco.editor.getModels()[0].setEOL(0), true)")
    qtbot.waitUntil(lambda: editor.text(MAIN) == SOURCE)
    js(
        qtbot,
        editor,
        "(monaco.editor.getModels()[0].applyEdits("
        "[{range:new monaco.Range(2,1,2,1),text:'// inserted\\n'}]), true)",
    )
    actual = js(qtbot, editor, "monaco.editor.getModels()[0].getValue()")
    qtbot.waitUntil(lambda: editor.text(MAIN) == actual)


def test_calls_before_ready_are_queued(qtbot) -> None:
    widget = MonacoEditor()
    widget.open_document(MAIN, SOURCE)  # queued until Monaco has loaded
    with qtbot.waitSignal(widget.ready, timeout=READY_TIMEOUT):
        widget.show()
    value = js(qtbot, widget, "monaco.editor.getModels()[0].getValue()")
    dispose(qtbot, widget)
    assert value == SOURCE


def test_bracket_pair_guides_setting(qtbot, dispose, settings_store, tmp_path) -> None:
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "demo"\n'
        '[package.metadata.nightexpress]\nboard = "stm32f103c6-minimal"\n',
        encoding="utf-8",
    )
    source = tmp_path / "src" / "main.rs"
    source.parent.mkdir()
    source.write_text(SOURCE, encoding="utf-8")
    _, controller = build_app([], settings_store, check_tools_on_start=False)
    window = controller.window
    dispose(window)
    controller.start()
    assert controller.projects.open_project(tmp_path)

    editor = window.editor_tabs.editor
    qtbot.waitUntil(lambda: editor.is_ready, timeout=READY_TIMEOUT)
    wait_js(qtbot, editor, "!!document.querySelector('.view-lines .view-line')", True)
    has_guides = "!!document.querySelector('.bracket-indent-guide')"
    window.actions_by_name["settings"].trigger()
    dialog = window.settings_dialog
    assert dialog.isVisible()
    dialog.tabs.setCurrentIndex(1)
    checkbox = dialog.application.options["bracket_pair_guides"]
    welcome_checkbox = window.welcome.settings.options["bracket_pair_guides"]
    assert not checkbox.isChecked() and not welcome_checkbox.isChecked()
    assert not js(qtbot, editor, has_guides)

    checkbox.click()
    assert settings_store.bracket_pair_guides() and welcome_checkbox.isChecked()
    wait_js(qtbot, editor, has_guides, True)
    checkbox.click()
    assert not settings_store.bracket_pair_guides() and not welcome_checkbox.isChecked()
    wait_js(qtbot, editor, has_guides, False)

    # The minimap is on by default (in an editor wide enough for it) and can be switched off.
    window.resize(1500, 900)
    shown = "monaco.editor.getEditors()[0].getOption(monaco.editor.EditorOption.minimap).enabled"
    minimap = dialog.application.options["minimap"]
    assert minimap.isChecked() and settings_store.minimap()
    wait_js(qtbot, editor, shown, True)
    minimap.click()
    assert (
        not settings_store.minimap() and not window.welcome.settings.options["minimap"].isChecked()
    )
    wait_js(qtbot, editor, shown, False)
    minimap.click()
    wait_js(qtbot, editor, shown, True)
    dialog.reject()


def test_open_switch_and_close_documents(qtbot, editor: MonacoEditor) -> None:
    editor.open_document(MAIN, SOURCE)
    editor.open_document(CARGO, '[package]\nname = "blink"\n')
    assert editor.documents == (MAIN, CARGO)
    assert editor.active_document == CARGO
    assert js(qtbot, editor, "monaco.editor.getModels().length") == 2
    languages = js(qtbot, editor, "monaco.editor.getModels().map(m => m.getLanguageId()).join(',')")
    assert languages == "rust,toml"

    editor.show_document(MAIN)
    editor.close_document(CARGO)
    assert editor.documents == (MAIN,)
    wait_js(qtbot, editor, "monaco.editor.getModels().length", 1)


def test_user_edit_updates_mirror_and_emits(qtbot, editor: MonacoEditor) -> None:
    editor.open_document(MAIN, SOURCE)
    with qtbot.waitSignal(editor.content_changed, timeout=5000) as blocker:
        js(qtbot, editor, "(monaco.editor.getModels()[0].setValue('fn main() {}\\n'), true)")
    assert blocker.args == [MAIN, "fn main() {}\n"]
    assert editor.text(MAIN) == "fn main() {}\n"


def test_replace_text_keeps_mirror_in_sync_without_signal(qtbot, editor: MonacoEditor) -> None:
    editor.open_document(MAIN, SOURCE)
    emitted: list[Any] = []
    editor.content_changed.connect(lambda *a: emitted.append(a))
    editor.replace_text(MAIN, "// reloaded\n")
    wait_js(qtbot, editor, "monaco.editor.getModels()[0].getValue()", "// reloaded\n")
    assert editor.text(MAIN) == "// reloaded\n"
    assert emitted == []  # the mirror already matched, so nothing is reported as a user edit


def test_diagnostics_become_markers(qtbot, editor: MonacoEditor) -> None:
    editor.open_document(MAIN, SOURCE)
    editor.set_diagnostics(
        [
            Diagnostic(DiagnosticLevel.WARNING, "unused variable: `x`", MAIN, 2, 9),
            Diagnostic(DiagnosticLevel.ERROR, "linker failed"),  # no location -> ignored
        ]
    )
    script = (
        "monaco.editor.getModelMarkers({}).map(m => [m.severity, m.startLineNumber, m.message])"
    )
    wait_js(qtbot, editor, script, [[4, 2, "unused variable: `x`"]])

    editor.set_diagnostics([])
    wait_js(qtbot, editor, script, [])


def test_reveal_moves_cursor(qtbot, editor: MonacoEditor) -> None:
    editor.open_document(MAIN, SOURCE)
    with qtbot.waitSignal(editor.cursor_moved, timeout=5000) as blocker:
        editor.reveal(MAIN, 2, 5)
    assert blocker.args == [2, 5]


def test_shortcut_commands_reach_python(qtbot, editor: MonacoEditor) -> None:
    # Monaco key bindings call bridge.commandRequested(name); simulate that call from JS.
    with qtbot.waitSignal(editor.command_requested, timeout=5000) as blocker:
        editor._page.runJavaScript(
            "new QWebChannel(qt.webChannelTransport,"
            " c => c.objects.bridge.commandRequested('upload'))"
        )
    assert blocker.args == ["upload"]
    received: list[str] = []
    editor.command_requested.connect(received.append)
    editor._bridge.commandRequested("rm -rf /")  # unknown commands are dropped
    assert received == []


def test_unknown_document_operations_raise(editor: MonacoEditor) -> None:
    with pytest.raises(KeyError):
        editor.show_document(MAIN)
    with pytest.raises(KeyError):
        editor.reveal(MAIN, 1)
    editor.close_document(MAIN)  # closing an unknown document is a no-op


@pytest.mark.parametrize(
    ("key", "code", "key_code", "modifiers", "command"),
    [
        ("F8", "F8", 119, {}, "next_problem"),
        ("F8", "F8", 119, {"shiftKey": True}, "previous_problem"),
        ("1", "Digit1", 49, {"cmd": True}, "focus_tree"),
        ("=", "Equal", 187, {"cmd": True}, "zoom_in"),
        ("-", "Minus", 189, {"cmd": True}, "zoom_out"),
        ("0", "Digit0", 48, {"cmd": True}, "zoom_reset"),
        ("F", "KeyF", 70, {"shiftKey": True, "altKey": True}, "format"),
        ("F5", "F5", 116, {}, "debug_start"),
        ("F5", "F5", 116, {"shiftKey": True}, "debug_stop"),
        ("F5", "F5", 116, {"cmd": True, "shiftKey": True}, "debug_restart"),
        ("F6", "F6", 117, {}, "debug_pause"),
        ("F10", "F10", 121, {}, "step_over"),
        ("F11", "F11", 122, {}, "step_in"),
        ("F11", "F11", 122, {"shiftKey": True}, "step_out"),
    ],
)
def test_new_shortcuts_pressed_in_the_editor(
    qtbot,
    editor: MonacoEditor,
    key: str,
    code: str,
    key_code: int,
    modifiers: dict[str, bool],
    command: str,
) -> None:
    """A real keydown in Monaco's input area: the key binding itself is exercised."""
    editor.open_document(MAIN, SOURCE)
    mods = dict(modifiers)
    if mods.pop("cmd", False):
        mods["metaKey" if sys.platform == "darwin" else "ctrlKey"] = True
    init = {"key": key, "code": code, "keyCode": key_code, "bubbles": True, **mods}
    script = (
        "(() => { const area = document.querySelector('#container textarea'); area.focus();"
        f" area.dispatchEvent(new KeyboardEvent('keydown', {json.dumps(init)})); }})()"
    )
    with qtbot.waitSignal(editor.command_requested, timeout=5000) as blocker:
        editor._page.runJavaScript(script)
    assert blocker.args == [command]


def test_editor_starts_in_the_theme_and_can_be_recoloured(qtbot, editor: MonacoEditor) -> None:
    import dataclasses

    from nightexpress.views.theme import palette

    background = (
        "getComputedStyle(document.querySelector('.monaco-editor'))"
        ".getPropertyValue('--vscode-editor-background').trim()"
    )
    editor.open_document(MAIN, SOURCE)  # Monaco builds its DOM with the first document
    # Asked from Python before the editor was created: no colours live in editor.js.
    wait_js(qtbot, editor, "!!document.querySelector('.monaco-editor')", True)
    assert js(qtbot, editor, background) == palette.EDITOR
    other = dataclasses.replace(
        palette.current(), dark=False, editor_colors={"editor.background": "#102030"}
    )
    editor.set_theme(other)
    wait_js(qtbot, editor, background, "#102030")
    editor.set_theme()  # back to the application's theme
    wait_js(qtbot, editor, background, palette.EDITOR)
    assert not [message for level, message in editor._page.console if level == "error"]


def test_every_bundled_theme_colours_the_editor(qtbot, editor: MonacoEditor) -> None:
    from nightexpress.services.theme_catalog import ThemeCatalog

    def variable(name: str) -> str:
        return (
            "getComputedStyle(document.querySelector('.monaco-editor'))"
            f".getPropertyValue('--vscode-{name}').trim()"
        )

    editor.open_document(MAIN, SOURCE)
    wait_js(qtbot, editor, "!!document.querySelector('.monaco-editor')", True)
    for theme in ThemeCatalog.load().themes:
        editor.set_theme(theme)
        wait_js(qtbot, editor, variable("editor-background"), theme.color("editor"))
        assert (
            js(qtbot, editor, variable("editorCursor-foreground"))
            == theme.editor_colors["editorCursor.foreground"]
        ), theme.id
    editor.set_theme()
    assert not [message for level, message in editor._page.console if level == "error"]


def test_editor_context_menu_is_opaque_and_themed(qtbot, editor: MonacoEditor) -> None:
    from nightexpress.services.theme_catalog import ThemeCatalog

    editor.open_document(MAIN, SOURCE)
    wait_js(qtbot, editor, "!!document.querySelector('.view-line span span')", True)
    editor._page.runJavaScript(
        """{
          const token = document.querySelector('.view-line span span');
          const rect = token.getBoundingClientRect();
          token.dispatchEvent(new MouseEvent('contextmenu', {
            bubbles: true, button: 2, clientX: rect.left + 1, clientY: rect.top + rect.height / 2,
          }));
        }"""
    )
    surface = "document.querySelector('.monaco-menu-container > .monaco-scrollable-element')"
    wait_js(qtbot, editor, f"!!{surface}", True)
    style = f"getComputedStyle({surface})"
    label = f"{surface}.querySelector('.action-label:not(.separator)')"
    assert js(qtbot, editor, f"getComputedStyle({label}).paddingInlineStart") == "8px"
    for end in (".action-menu-item > .action-label:last-child", ".keybinding"):
        item = f"{surface}.querySelector('{end}')"
        assert js(qtbot, editor, f"getComputedStyle({item}).paddingInlineEnd") == "8px"

    def rgb(color: str) -> str:
        red, green, blue, _ = QColor(color).getRgb()
        return f"rgb({red}, {green}, {blue})"

    for theme in ThemeCatalog.load().themes:
        editor.set_theme(theme)
        expected = [rgb(theme.color("surface")), rgb(theme.color("text"))]
        wait_js(qtbot, editor, f"[{style}.backgroundColor, {style}.color]", expected)


def test_command_palette_looks_like_quick_open(qtbot, editor: MonacoEditor) -> None:
    from nightexpress.services.theme_catalog import ThemeCatalog
    from nightexpress.views.editor.monaco_editor import EditorAction

    editor.open_document(MAIN, SOURCE)
    editor.trigger_action(EditorAction.COMMAND_PALETTE)
    widget = "document.querySelector('.quick-input-widget')"
    row = f"{widget}.querySelector('.monaco-list-row.focused')"
    wait_js(qtbot, editor, f"!!({widget} && {row})", True)
    assert js(qtbot, editor, f"getComputedStyle({widget}).borderRadius") == "8px"
    assert js(qtbot, editor, f"getComputedStyle({row}).outlineStyle") == "none"
    # Rows are roomier than Monaco's fixed 22 px.
    assert js(qtbot, editor, f"{row}.getBoundingClientRect().height") > 26

    def rgb(color: str) -> str:
        red, green, blue, _ = QColor(color).getRgb()
        return f"rgb({red}, {green}, {blue})"

    box = f"{widget}.querySelector('.monaco-inputbox')"
    colors = (
        f"[getComputedStyle({widget}).backgroundColor, getComputedStyle({widget}).color,"
        f" getComputedStyle({row}).backgroundColor, getComputedStyle({box}).borderColor]"
    )
    for theme in ThemeCatalog.load().themes:
        editor.set_theme(theme)
        expected = [
            rgb(theme.color(token)) for token in ("surface", "text", "accent_soft", "focus")
        ]
        wait_js(qtbot, editor, colors, expected)


def _decorations(path: Path) -> str:
    """JS: the debugger marks of ``path`` as sorted [line, glyph class, line class] rows."""
    return (
        f"monaco.editor.getModel(monaco.Uri.file({json.dumps(str(path))})).getAllDecorations()"
        ".filter(d => /ne-/.test(d.options.glyphMarginClassName || ''))"
        ".map(d => [d.range.startLineNumber, d.options.glyphMarginClassName,"
        " d.options.className || null])"
        ".sort((a, b) => a[0] - b[0] || a[1].localeCompare(b[1]))"
    )


def _click_gutter(qtbot, editor: MonacoEditor, line: int, area: str) -> None:
    """A real mouse click in the glyph margin or on the line number of ``line``."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    wait_js(qtbot, editor, "!!document.querySelector('.view-lines .view-line')", True)
    x, y = js(
        qtbot,
        editor,
        "(() => { const e = monaco.editor.getEditors()[0], l = e.getLayoutInfo();"
        f" const p = e.getScrolledVisiblePosition({{lineNumber: {line}, column: 1}});"
        " const r = document.getElementById('container').getBoundingClientRect();"
        f" const left = l.{area}Left + l.{area}Width / 2;"
        " return [Math.round(r.left + left), Math.round(r.top + p.top + p.height / 2)]; })()",
    )
    target = editor._view.focusProxy() or editor._view
    QTest.mouseClick(
        target, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(x, y)
    )


@pytest.mark.parametrize("area", ["glyphMargin", "lineNumbers"])
def test_gutter_click_asks_for_a_breakpoint(qtbot, editor: MonacoEditor, area: str) -> None:
    editor.open_document(MAIN, SOURCE)
    with qtbot.waitSignal(editor.breakpoint_toggled, timeout=5000) as blocker:
        _click_gutter(qtbot, editor, 2, area)
    assert blocker.args == [MAIN, 2]
    # Python decides: the click itself draws nothing.
    qtbot.wait(100)
    assert js(qtbot, editor, _decorations(MAIN)) == []


def test_breakpoint_toggle_of_unknown_document_is_dropped(editor: MonacoEditor) -> None:
    received: list[Any] = []
    editor.breakpoint_toggled.connect(lambda *a: received.append(a))
    editor._bridge.breakpointToggled(str(CARGO), 1)
    assert received == []


def test_breakpoints_and_execution_line_are_drawn(qtbot, editor: MonacoEditor) -> None:
    editor.open_document(MAIN, SOURCE)
    editor.set_breakpoints(MAIN, [2, 1, 9], verified=[2])  # line 9 does not exist
    wait_js(
        qtbot,
        editor,
        _decorations(MAIN),
        [[1, "ne-breakpoint ne-unverified", None], [2, "ne-breakpoint", None]],
    )
    editor.set_execution_line(MAIN, 2)
    wait_js(
        qtbot,
        editor,
        _decorations(MAIN),
        [
            [1, "ne-breakpoint ne-unverified", None],
            [2, "ne-breakpoint", None],
            [2, "ne-execution-arrow", "ne-execution-line"],
        ],
    )
    wait_js(qtbot, editor, "!!document.querySelector('.ne-execution-line')", True)

    editor.set_breakpoints(MAIN, [3], verified=[3])  # replaces the previous ones
    editor.set_execution_line(None, None)
    wait_js(qtbot, editor, _decorations(MAIN), [[3, "ne-breakpoint", None]])


def test_marks_follow_edits_and_survive_reopening(qtbot, editor: MonacoEditor) -> None:
    editor.set_breakpoints(MAIN, [2], verified=[])  # before the document is open
    editor.open_document(MAIN, SOURCE)
    editor.set_execution_line(MAIN, 3)
    wait_js(
        qtbot,
        editor,
        _decorations(MAIN),
        [[2, "ne-breakpoint ne-unverified", None], [3, "ne-execution-arrow", "ne-execution-line"]],
    )
    js(
        qtbot,
        editor,
        "(monaco.editor.getModels()[0].applyEdits("
        "[{range: new monaco.Range(1, 1, 1, 1), text: '// added\\n'}]), true)",
    )
    wait_js(
        qtbot,
        editor,
        _decorations(MAIN),
        [[3, "ne-breakpoint ne-unverified", None], [4, "ne-execution-arrow", "ne-execution-line"]],
    )

    editor.open_document(CARGO, '[package]\nname = "blink"\n')
    editor.show_document(MAIN)
    wait_js(qtbot, editor, "monaco.editor.getEditors()[0].getModel().uri.path", MAIN.as_posix())
    assert js(qtbot, editor, _decorations(MAIN))[0] == [3, "ne-breakpoint ne-unverified", None]

    editor.close_document(MAIN)
    editor.open_document(MAIN, SOURCE)
    wait_js(
        qtbot,
        editor,
        _decorations(MAIN),
        [[3, "ne-breakpoint ne-unverified", None], [3, "ne-execution-arrow", "ne-execution-line"]],
    )


def test_debug_marks_take_theme_colours(qtbot, editor: MonacoEditor) -> None:
    from nightexpress.services.theme_catalog import ThemeCatalog
    from nightexpress.views.theme import palette

    def variable(name: str) -> str:
        return f"getComputedStyle(document.documentElement).getPropertyValue('--ne-{name}').trim()"

    editor.open_document(MAIN, SOURCE)
    themes = ThemeCatalog.load().themes
    assert {theme.dark for theme in themes} == {True, False}
    for theme in themes:
        editor.set_theme(theme)
        colors = palette.debug_colors(theme)
        assert colors["breakpoint"] == theme.color("error")
        wait_js(qtbot, editor, variable("breakpoint"), colors["breakpoint"])
        assert js(qtbot, editor, variable("execution-line")) == colors["execution_line"]
    editor.set_theme()


def test_f9_toggles_a_breakpoint_on_the_cursor_line(qtbot, editor: MonacoEditor) -> None:
    editor.open_document(MAIN, SOURCE)
    editor.reveal(MAIN, 2, 3)
    commands: list[str] = []
    editor.command_requested.connect(commands.append)
    init = {"key": "F9", "code": "F9", "keyCode": 120, "bubbles": True}
    script = (
        "(() => { const area = document.querySelector('#container textarea'); area.focus();"
        f" area.dispatchEvent(new KeyboardEvent('keydown', {json.dumps(init)})); }})()"
    )
    with qtbot.waitSignal(editor.breakpoint_toggled, timeout=5000) as blocker:
        editor._page.runJavaScript(script)
    assert blocker.args == [MAIN, 2]
    assert commands == []


BREAKPOINT_LINES = (
    "(() => monaco.editor.getModels()[0].getAllDecorations()"
    ".filter((d) => (d.options.glyphMarginClassName || '').includes('ne-breakpoint'))"
    ".map((d) => d.range.startLineNumber).sort((a, b) => a - b))()"
)
TWO_FUNCTIONS = "fn a() {\n    let x = 1;\n}\nfn b() {\n    let y = 2;\n}\n"


@pytest.mark.parametrize(
    ("new_text", "lines"),
    [
        (TWO_FUNCTIONS.replace("    let", "        let"), [2, 5]),  # rustfmt re-indents
        ("// header\n\n" + TWO_FUNCTIONS, [4, 7]),  # lines added above: the marks follow
        (TWO_FUNCTIONS.replace("fn b() {\n", "// b\nfn b() {\n"), [2, 6]),
    ],
)
def test_replacing_the_text_keeps_breakpoints_with_their_code(qtbot, editor, new_text, lines):
    editor.open_document(MAIN, TWO_FUNCTIONS)
    editor.set_breakpoints(MAIN, [2, 5], [2, 5])
    assert js(qtbot, editor, BREAKPOINT_LINES) == [2, 5]
    moved: list[tuple[int, ...]] = []
    editor.breakpoints_moved.connect(lambda _path, found: moved.append(found))
    editor.replace_text(MAIN, new_text)
    assert js(qtbot, editor, BREAKPOINT_LINES) == lines
    assert js(qtbot, editor, "monaco.editor.getModels()[0].getValue()") == new_text
    assert moved in ([], [tuple(lines)])  # reported only when they really moved


def test_a_line_wise_replacement_is_one_undo_step(qtbot, editor):
    editor.open_document(MAIN, TWO_FUNCTIONS)
    js(qtbot, editor, "true")
    formatted = "// top\n" + TWO_FUNCTIONS.replace("    let", "        let") + "// end\n"
    editor.replace_text(MAIN, formatted)
    js(qtbot, editor, "(monaco.editor.getModels()[0].undo(), true)")
    assert js(qtbot, editor, "monaco.editor.getModels()[0].getValue()") == TWO_FUNCTIONS


def test_line_wise_replacement_always_ends_with_the_exact_text(qtbot, editor):
    """Random rewrites, CRLF and missing final newlines: the text must come out exact."""
    import random

    rng = random.Random(7)
    words = ["fn a() {", "    let x = 1;", "}", "", "// note", "loop {}", "x += 1;"]
    cases = []
    for _ in range(40):
        before = [rng.choice(words) for _ in range(rng.randint(0, 12))]
        after = list(before)
        for _ in range(rng.randint(1, 5)):
            spot = rng.randint(0, len(after))
            action = rng.choice(("insert", "delete", "change"))
            if action == "insert" or not after:
                after.insert(spot, rng.choice(words))
            elif action == "delete":
                del after[min(spot, len(after) - 1)]
            else:
                after[min(spot, len(after) - 1)] = rng.choice(words)
        eol = rng.choice(("\n", "\r\n"))
        tail = rng.choice(("", eol))
        cases.append((eol.join(before) + tail, eol.join(after) + rng.choice(("", eol))))
    script = (
        "(() => { const cases = " + json.dumps(cases) + "; const bad = [];"
        " for (const [before, after] of cases) {"
        "  window.stmr.openDocument('/tmp/case.rs', before, 'rust', 1);"
        "  window.stmr.replaceText('/tmp/case.rs', after, 2);"
        "  const model = monaco.editor.getModels().find((m) => m.uri.path === '/tmp/case.rs');"
        "  const expected = after.split(/\\r\\n|\\r|\\n/).join(model.getEOL());"
        "  if (model.getValue() !== expected) bad.push([before, after, model.getValue()]);"
        "  window.stmr.closeDocument('/tmp/case.rs'); }"
        " return bad; })()"
    )
    assert js(qtbot, editor, script) == []
