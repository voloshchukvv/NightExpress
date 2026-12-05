from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from nightexpress.controllers.project_controller import ProjectController
from nightexpress.controllers.project_search_controller import ProjectSearchController
from nightexpress.models.state import AppModel, ProjectModel
from nightexpress.services.board_catalog import BoardCatalog
from nightexpress.views.editor.monaco_editor import EditorAction, monaco_installed
from nightexpress.views.main_window import MainWindow, SaveChoice

pytestmark = [pytest.mark.ui, pytest.mark.skipif(not monaco_installed(), reason="Monaco missing")]
REFERENCE = Path(__file__).resolve().parents[2] / "reference/blinky_f103c6"


@pytest.fixture
def env(qtbot, dispose, settings_store, tmp_path):
    project = tmp_path / "Blink"
    shutil.copytree(REFERENCE, project, ignore=shutil.ignore_patterns("target", "*.bin"))
    window = MainWindow("NightExpress", "review")
    dispose(window)
    window.show()
    model, app = ProjectModel(), AppModel()
    app.screen_changed.connect(window.set_screen)
    projects = ProjectController(window, app, model, BoardCatalog.load(), settings_store)
    search = ProjectSearchController(window, model, projects)
    qtbot.waitUntil(lambda: window.editor_tabs.editor.is_ready, timeout=20_000)
    assert projects.open_project(project)
    window.ask_confirm = lambda *args: True
    window.ask_save_changes = lambda *_: SaveChoice.DISCARD
    return window, projects, search, model, project


def run_search(qtbot, search, query="needle"):
    search.dialog.query.setText(query)
    with qtbot.waitSignal(search.finished, timeout=10_000):
        search.search()


def test_search_and_replace_preserve_unsaved_tabs_and_write_closed_files(qtbot, env):
    window, projects, search, model, root = env
    main = root / "src/main.rs"
    other = root / "src/other.rs"
    before = main.read_text()
    projects.replace_file_text(main, "// needle needle\n")
    other.write_text("// needle\n")
    search.show(True)
    run_search(qtbot, search)
    assert search._result.count == 3
    search.dialog.replacement.setText("new")
    with qtbot.waitSignal(search.finished, timeout=10_000):
        search.replace_matches()
    assert window.editor_tabs.text(main) == "// new new\n"
    assert model.is_dirty(main) and main.read_text() == before
    assert other.read_text() == "// new\n"
    assert "3" in search.dialog.status.text()
    window.editor_tabs.editor.trigger_action(EditorAction.UNDO)
    qtbot.waitUntil(lambda: window.editor_tabs.text(main) == "// needle needle\n")


def test_replace_stale_preview_does_not_overwrite_external_edits(qtbot, env):
    _, _, search, _, root = env
    path = root / "src/other.rs"
    path.write_text("needle")
    run_search(qtbot, search)
    path.write_text("external version")
    search.dialog.replacement.setText("new")
    with qtbot.waitSignal(search.finished, timeout=10_000):
        search.replace_matches()
    assert path.read_text() == "external version"
    assert "змінився після пошуку" in search.dialog.status.text()


def test_match_navigation_single_replace_and_cancelled_confirmation(qtbot, env):
    window, _projects, search, _, root = env
    other = root / "src/other.rs"
    other.write_text("// first\n// needle needle\n")
    run_search(qtbot, search)
    row = search.dialog.results.topLevelItem(0).child(1)
    search.dialog.results.setCurrentItem(row)
    search.dialog._activate(row, 0)
    assert window.editor_tabs.current_path == other
    search.dialog.replacement.setText("new")
    window.ask_confirm = lambda *args: False
    search.replace_matches()
    assert window.editor_tabs.text(other) == "// first\n// needle needle\n"
    with qtbot.waitSignal(search.finished, timeout=10_000):
        search.replace_matches(False)
    assert window.editor_tabs.text(other) == "// first\n// needle new\n"
    assert other.read_text() == "// first\n// needle needle\n"


def test_old_search_result_is_discarded_after_project_close(qtbot, env):
    _window, projects, search, model, _ = env
    search.dialog.query.setText("fn")
    search.search()
    assert projects.close_project()
    qtbot.waitUntil(lambda: search._pool.activeThreadCount() == 0)
    qtbot.wait(20)
    assert model.config is None and search._result is None
    assert search.dialog.results.topLevelItemCount() == 0


def test_board_change_keeps_the_dialog_and_its_results(qtbot, env):
    _window, _projects, search, model, root = env
    (root / "src/other.rs").write_text("// needle\n")
    search.show(True)
    run_search(qtbot, search)
    model.set_config(replace(model.config, board_id="another-board"))
    assert search.dialog.isVisible()
    assert search._result is not None and search._result.count == 1
    assert search.dialog.replace_all.isEnabled()


def test_closing_the_dialog_lets_a_replacement_finish(qtbot, env):
    window, _projects, search, _model, root = env
    other = root / "src/other.rs"
    other.write_text("// needle\n")
    toasts = []
    window.notify = lambda *args, **kwargs: toasts.append(args)
    search.show(True)
    run_search(qtbot, search)
    search.dialog.replacement.setText("new")
    with qtbot.waitSignal(search.finished, timeout=10_000):
        search.replace_matches()
        search.dialog.reject()
    assert not search._cancel.is_set()
    assert other.read_text() == "// new\n"
    assert toasts and "1" in toasts[0][1]
