"""DocumentManager without a window: a fake editor, fake prompts, real files."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from document_fakes import FakeBuffers, FakePrompts, type_text

from nightexpress.controllers.document_manager import DocumentManager
from nightexpress.models.state import ProjectModel
from nightexpress.services.file_service import FileService
from nightexpress.views.main_window import SaveChoice


@pytest.fixture
def env(tmp_path: Path):
    project, buffers, prompts = ProjectModel(), FakeBuffers(), FakePrompts()
    saved_before: list[Path] = []
    moves: list[tuple[Path, Path]] = []
    documents = DocumentManager(
        project,
        buffers,
        prompts,
        FileService(),
        before_save=saved_before.append,
        moved=lambda old, new: moves.append((old, new)),
    )
    main = tmp_path / "main.rs"
    main.write_text("fn main() {}\n")
    return documents, project, buffers, prompts, main, saved_before, moves


def test_dirty_follows_the_difference_from_disk(env) -> None:
    documents, project, buffers, _, main, _, _ = env
    assert documents.open_file(main)
    assert project.active_file == main and documents.saved_text(main) == "fn main() {}\n"
    type_text(documents, buffers, main, "fn main() { loop {} }\n")
    assert project.is_dirty(main)
    type_text(documents, buffers, main, "fn main() {}\n")
    assert not project.is_dirty(main)


def test_save_runs_the_hook_writes_and_clears_dirty(env) -> None:
    documents, project, buffers, _, main, saved_before, _ = env
    documents.open_file(main)
    type_text(documents, buffers, main, "// saved\n")
    assert documents.save_all()
    assert saved_before == [main]
    assert main.read_text() == "// saved\n" and documents.saved_text(main) == "// saved\n"
    assert not project.dirty_files


def test_open_error_is_shown_and_nothing_opens(env, tmp_path: Path) -> None:
    documents, project, _, prompts, _, _, _ = env
    assert not documents.open_file(tmp_path / "missing.rs")
    assert prompts.errors and not project.open_files


@pytest.mark.parametrize(
    ("choice", "closed", "on_disk"),
    [
        (SaveChoice.CANCEL, False, "fn main() {}\n"),
        (SaveChoice.DISCARD, True, "fn main() {}\n"),
        (SaveChoice.SAVE, True, "// edited\n"),
    ],
)
def test_closing_an_unsaved_file_asks_once(env, choice, closed, on_disk) -> None:
    documents, project, buffers, prompts, main, _, _ = env
    documents.open_file(main)
    type_text(documents, buffers, main, "// edited\n")
    prompts.choice = choice
    assert documents.close_files([main]) is closed
    assert prompts.asked == [["main.rs"]]
    assert (main not in project.open_files) is closed
    assert main.read_text() == on_disk
    if closed:
        assert documents.saved_text(main) is None and main not in buffers.texts


def test_refresh_from_disk_reports_only_real_changes(env) -> None:
    documents, _, _, _, main, _, _ = env
    documents.open_file(main)
    assert documents.refresh_from_disk(main) is None  # nothing happened
    stat = main.stat()
    main.write_text("fn main() {}\n")  # rewritten with the same text
    os.utime(main, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
    assert documents.refresh_from_disk(main) is None
    main.write_text("// from git\n")
    os.utime(main, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2 * 10**9))
    assert documents.refresh_from_disk(main) == "// from git\n"
    assert documents.saved_text(main) == "// from git\n"
    assert documents.refresh_from_disk(main) is None  # already seen
    main.unlink()
    assert documents.refresh_from_disk(main) is None  # deleted: the editor keeps the text


def test_reload_from_disk_drops_unsaved_changes(env) -> None:
    documents, project, buffers, _, main, _, _ = env
    documents.open_file(main)
    type_text(documents, buffers, main, "// mine\n")
    documents.reload_from_disk(main)
    assert buffers.texts[main] == "fn main() {}\n" and not project.is_dirty(main)


def test_conditional_replace_updates_dirty_state(env) -> None:
    documents, project, buffers, _, main, _, _ = env
    documents.open_file(main)
    results: list[bool] = []
    documents.replace_text_if_unchanged(main, "stale", "// new\n", results.append)
    documents.replace_text_if_unchanged(main, "fn main() {}\n", "// new\n", results.append)
    assert results == [False, True]
    assert buffers.texts[main] == "// new\n" and project.is_dirty(main)


def test_renamed_folder_keeps_unsaved_text_and_the_active_tab(env, tmp_path: Path) -> None:
    documents, project, buffers, _, main, _, moves = env
    folder = tmp_path / "src"
    folder.mkdir()
    (folder / "a.rs").write_text("// a\n")
    (folder / "b.rs").write_text("// b\n")
    documents.open_file(folder / "a.rs")
    documents.open_file(folder / "b.rs")
    documents.open_file(main)
    type_text(documents, buffers, folder / "a.rs", "// a, unsaved\n")
    renamed = tmp_path / "lib"
    folder.rename(renamed)
    documents.move_open_files(folder, renamed)
    assert set(project.open_files) == {main, renamed / "a.rs", renamed / "b.rs"}
    assert buffers.texts[renamed / "a.rs"] == "// a, unsaved\n"
    assert project.is_dirty(renamed / "a.rs") and not project.is_dirty(renamed / "b.rs")
    assert moves == [(folder / "a.rs", renamed / "a.rs"), (folder / "b.rs", renamed / "b.rs")]
    assert project.active_file == main
