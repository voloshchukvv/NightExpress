"""ExternalChangeWatcher without a window: what the user is told about changes on disk."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from document_fakes import FakeBuffers, FakePrompts, type_text

from nightexpress.controllers.document_manager import DocumentManager
from nightexpress.controllers.external_change_watcher import ExternalChangeWatcher
from nightexpress.models.state import ProjectModel
from nightexpress.services.file_service import FileService
from nightexpress.views.toast import ToastKind


class FakeNotices:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.toasts: list[tuple] = []

    def show_message(self, text: str, timeout_ms: int = 5000) -> None:
        self.messages.append(text)

    def notify(self, title, text="", kind=ToastKind.INFO, action_text=None, action=None):
        self.toasts.append((title, text, kind, action_text, action))


def write_later(path: Path, text: str) -> None:
    """Change the file so that even a coarse timestamp moves on."""
    info = path.stat()
    path.write_text(text)
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))


@pytest.fixture
def env(tmp_path: Path):
    project, buffers, notices = ProjectModel(), FakeBuffers(), FakeNotices()
    documents = DocumentManager(project, buffers, FakePrompts(), FileService())
    watcher = ExternalChangeWatcher(
        documents, project, notices, lambda p: p.relative_to(tmp_path).as_posix(), interval_ms=0
    )
    main = tmp_path / "main.rs"
    main.write_text("fn main() {}\n")
    documents.open_file(main)
    return watcher, documents, project, buffers, notices, main


def test_clean_tab_is_reread_quietly(env) -> None:
    watcher, _, project, buffers, notices, main = env
    watcher.check()
    assert notices.messages == [] and notices.toasts == []
    write_later(main, "// from git\n")
    watcher.check()
    assert buffers.texts[main] == "// from git\n" and not project.is_dirty(main)
    assert len(notices.messages) == 1 and "main.rs" in notices.messages[0]
    assert notices.toasts == []


def test_unsaved_tab_is_kept_and_the_user_offered_a_reload_once(env) -> None:
    watcher, _, project, buffers, notices, main = env
    type_text(watcher._documents, buffers, main, "// mine\n")
    write_later(main, "// theirs\n")
    watcher.check()
    watcher.check()  # asked once per change
    assert buffers.texts[main] == "// mine\n" and project.is_dirty(main)
    ((_title, text, kind, action_text, action),) = notices.toasts
    assert "main.rs" in text and kind is ToastKind.WARNING and action_text
    action()
    assert buffers.texts[main] == "// theirs\n" and not project.is_dirty(main)


def test_disk_catching_up_with_the_tab_clears_dirty(env) -> None:
    watcher, documents, project, buffers, notices, main = env
    type_text(documents, buffers, main, "// same\n")
    write_later(main, "// same\n")  # e.g. saved by another editor with the same text
    watcher.check()
    assert not project.is_dirty(main) and notices.toasts == [] and notices.messages == []


def test_timer_polls_the_open_files(qtbot, env, tmp_path: Path) -> None:
    _, documents, project, buffers, notices, main = env
    polling = ExternalChangeWatcher(documents, project, notices, str, interval_ms=10)
    write_later(main, "// polled\n")
    qtbot.waitUntil(lambda: buffers.texts[main] == "// polled\n", timeout=2000)
    assert polling._timer.isActive()
