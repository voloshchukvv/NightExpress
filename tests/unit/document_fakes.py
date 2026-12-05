"""Fakes for the editor and the window, so documents can be tested without widgets."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from nightexpress.controllers.document_manager import DocumentManager
from nightexpress.views.main_window import SaveChoice


class FakeBuffers:
    def __init__(self) -> None:
        self.texts: dict[Path, str] = {}
        self.current_path: Path | None = None
        self.revealed: list[tuple[Path, int, int]] = []

    def open_file(self, path: Path, text: str) -> None:
        self.texts[path] = text
        self.current_path = path

    def close_file(self, path: Path) -> None:
        self.texts.pop(path, None)
        if self.current_path == path:
            self.current_path = next(iter(self.texts), None)

    def set_current(self, path: Path) -> None:
        self.current_path = path

    def text(self, path: Path) -> str | None:
        return self.texts.get(path)

    def reveal(self, path: Path, line: int, column: int = 1) -> None:
        self.current_path = path
        self.revealed.append((path, line, column))

    def replace_text(self, path: Path, text: str) -> None:
        self.texts[path] = text

    def replace_text_if_unchanged(
        self, path: Path, expected: str, text: str, done: Callable[[bool], None]
    ) -> None:
        ok = self.texts.get(path) == expected
        if ok:
            self.texts[path] = text
        done(ok)


class FakePrompts:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.asked: list[list[str]] = []
        self.choice = SaveChoice.CANCEL

    def show_error(self, title: str, text: str) -> None:
        self.errors.append(title)

    def ask_save_changes(self, file_names: Sequence[str]) -> SaveChoice:
        self.asked.append(list(file_names))
        return self.choice


def type_text(documents: DocumentManager, buffers: FakeBuffers, path: Path, text: str) -> None:
    """What the editor does on a keystroke: the buffer changes, then content_changed."""
    buffers.texts[path] = text
    documents.text_changed(path, text)
