"""SessionController without a window: tabs and cursors survive closing the project."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from document_fakes import FakeBuffers, FakePrompts

from nightexpress.controllers.document_manager import DocumentManager
from nightexpress.controllers.session_controller import SessionController
from nightexpress.models.entities import ProjectConfig, UploadMethod
from nightexpress.models.state import ProjectModel
from nightexpress.services.file_service import FileService


class DictStore:
    def __init__(self) -> None:
        self.sessions: dict[Path, dict[str, Any]] = {}

    def project_session(self, project: Path) -> dict[str, Any]:
        return self.sessions.get(project, {})

    def set_project_session(self, project: Path, session: dict[str, Any]) -> None:
        self.sessions[project] = session


@pytest.fixture
def env(tmp_path: Path):
    for name in ("main.rs", "app.rs"):
        (tmp_path / "src").mkdir(exist_ok=True)
        (tmp_path / "src" / name).write_text(f"// {name}\n")
    project, buffers, store = ProjectModel(), FakeBuffers(), DictStore()
    documents = DocumentManager(project, buffers, FakePrompts(), FileService())
    session = SessionController(project, documents, buffers, store)
    project.open_project(ProjectConfig(tmp_path, "blink", "board", UploadMethod.PROBE_RS))
    return session, documents, project, buffers, store, tmp_path


def reopen(project: ProjectModel, root: Path) -> None:
    project.close_project()
    project.open_project(ProjectConfig(root, "blink", "board", UploadMethod.PROBE_RS))


def test_tabs_active_file_and_cursor_are_saved_and_restored(env) -> None:
    session, documents, project, buffers, store, root = env
    main, app = root / "src/main.rs", root / "src/app.rs"
    documents.open_file(app)
    session.cursor_moved(3, 7)
    documents.open_file(main)
    session.cursor_moved(1, 2)
    documents.open_file(app)  # back to app.rs: the active tab
    session.save()
    assert store.sessions[root] == {
        "open": ["src/app.rs", "src/main.rs"],
        "active": "src/app.rs",
        "cursors": {"src/app.rs": [3, 7], "src/main.rs": [1, 2]},
    }
    session.clear()
    reopen(project, root)
    buffers.revealed.clear()
    assert session.restore(root)
    assert project.open_files == (app, main) and project.active_file == app
    assert buffers.revealed == [(app, 3, 7)]


def test_nothing_to_restore_or_files_gone(env) -> None:
    session, _, project, _, store, root = env
    assert not session.restore(root)
    store.sessions[root] = {"open": ["src/gone.rs", "../outside.rs", 42], "active": "src/gone.rs"}
    assert not session.restore(root) and project.open_files == ()


def test_bad_cursor_or_active_entries_are_ignored(env) -> None:
    session, _, project, buffers, store, root = env
    store.sessions[root] = {
        "open": ["src/main.rs", "src/app.rs"],
        "active": "src/missing.rs",
        "cursors": {"src/app.rs": [0, "x"]},
    }
    assert session.restore(root)
    assert project.active_file == root / "src/app.rs"  # the last one opened
    assert buffers.revealed == []


def test_cursor_follows_a_renamed_file(env) -> None:
    session, documents, _, buffers, _, root = env
    old = root / "src/app.rs"
    documents.open_file(old)
    session.cursor_moved(5, 1)
    new = root / "src/application.rs"
    session.file_moved(old, new)
    assert session.cursor(old) is None and session.cursor(new) == (5, 1)
    assert buffers.revealed[-1] == (new, 5, 1)
