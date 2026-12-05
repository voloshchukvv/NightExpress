"""Open documents: the editor tabs, their unsaved state and what was last seen on disk.

The single owner of "what is on disk" versus "what is in the tab": the text last read or
written and the file signature it had. Opening, saving, closing, renaming and noticing changes
made by other programs all go through here, so the dirty flags of ProjectModel stay in step.

Plain Python on purpose: ProjectController wires the window's signals to these methods (in the
same order as before), and tests can drive it with a fake editor and fake prompts.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Protocol

from nightexpress.i18n import _
from nightexpress.models.state import ProjectModel
from nightexpress.services.file_service import FileService, FileServiceError, FileSignature
from nightexpress.views.main_window import SaveChoice


class EditorBuffers(Protocol):
    """The part of EditorTabsView documents need."""

    @property
    def current_path(self) -> Path | None: ...

    def open_file(self, path: Path, text: str) -> None: ...

    def close_file(self, path: Path) -> None: ...

    def set_current(self, path: Path) -> None: ...

    def text(self, path: Path) -> str | None: ...

    def replace_text(self, path: Path, text: str) -> None: ...

    def replace_text_if_unchanged(
        self, path: Path, expected: str, text: str, done: Callable[[bool], None]
    ) -> None: ...


class DocumentPrompts(Protocol):
    """The questions documents ask; MainWindow, or a fake in tests."""

    def show_error(self, title: str, text: str) -> None: ...

    def ask_save_changes(self, file_names: Sequence[str]) -> SaveChoice: ...


class DocumentManager:
    def __init__(
        self,
        project: ProjectModel,
        buffers: EditorBuffers,
        prompts: DocumentPrompts,
        files: FileService,
        before_save: Callable[[Path], None] = lambda _path: None,
        moved: Callable[[Path, Path], None] = lambda _old, _new: None,
    ) -> None:
        """``before_save`` runs just before a file is written (format on save); ``moved`` after
        an open file was reopened under its new name (the cursor follows it)."""
        self._project = project
        self._buffers = buffers
        self._prompts = prompts
        self._files = files
        self._before_save = before_save
        self._moved = moved
        self._saved: dict[Path, str] = {}  # last text written to / read from disk
        self._signatures: dict[Path, FileSignature | None] = {}  # of the files when last seen

    # --- state ---------------------------------------------------------------------------------

    @property
    def open_files(self) -> tuple[Path, ...]:
        return self._project.open_files

    def saved_text(self, path: Path) -> str | None:
        """The text last read from or written to disk for an open file."""
        return self._saved.get(path)

    def text(self, path: Path) -> str | None:
        """The text in the editor, unsaved changes included."""
        return self._buffers.text(path)

    # --- open / close --------------------------------------------------------------------------

    def open_file(self, path: Path) -> bool:
        if path in self._project.open_files:
            self._project.set_active_file(path)
            self._buffers.set_current(path)
            return True
        try:
            text = self._files.read_text(path)
        except FileServiceError as exc:
            self._prompts.show_error(_("Не вдалося відкрити файл"), str(exc))
            return False
        self._saved[path] = text
        self._signatures[path] = self._files.signature(path)
        self._project.open_file(path)
        self._buffers.open_file(path, text)
        return True

    def close_file(self, path: Path) -> bool:
        if path in self._project.dirty_files and not self.resolve_unsaved([path]):
            return False
        self.close_silently(path)
        return True

    def close_files(self, paths: Iterable[Path]) -> bool:
        """Close several tabs with one question about all their unsaved changes."""
        targets = [p for p in paths if p in self._project.open_files]
        if not self.resolve_unsaved([p for p in targets if self._project.is_dirty(p)]):
            return False
        for path in targets:
            self.close_silently(path)
        return True

    def close_other_files(self, keep: Path) -> bool:
        closed = self.close_files(p for p in self._project.open_files if p != keep)
        if closed and keep in self._project.open_files:
            self.open_file(keep)
        return closed

    def close_silently(self, path: Path) -> None:
        """Close without asking: the file is gone, or its changes were already resolved."""
        self._project.set_dirty(path, False)
        self._buffers.close_file(path)
        self._project.close_file(path)
        self._saved.pop(path, None)
        self._signatures.pop(path, None)
        # Tabs can be dragged, so the tab bar and the model may pick different neighbours of
        # a closed tab: the file on screen is the active one.
        shown = self._buffers.current_path
        if shown is not None and shown in self._project.open_files:
            self._project.set_active_file(shown)

    def close_all_tabs(self) -> None:
        """When the project closes: the tabs go, the model is closed by the caller."""
        for path in list(self._project.open_files):
            self._buffers.close_file(path)

    def forget(self) -> None:
        """Drop what was known about the disk once the project is closed."""
        self._saved.clear()
        self._signatures.clear()

    def select(self, path: Path) -> None:
        """A tab was picked in the tab bar."""
        if path in self._project.open_files:
            self._project.set_active_file(path)

    def files_under(self, path: Path) -> list[Path]:
        """Open files equal to ``path`` or inside the folder ``path``."""
        return [p for p in self._project.open_files if p == path or path in p.parents]

    def move_open_files(self, old: Path, new: Path) -> None:
        """After a rename on disk: tabs follow the file or folder with their unsaved text."""
        active = self._project.active_file
        new_active: Path | None = None
        for source in self.files_under(old):
            target = new if source == old else new / source.relative_to(old)
            text = self._buffers.text(source)
            dirty = self._project.is_dirty(source)
            self.close_silently(source)
            if not self.open_file(target):
                continue
            if dirty and text is not None:
                self._buffers.replace_text(target, text)
                self._project.set_dirty(target, True)
            self._moved(source, target)
            if source == active:
                new_active = target
        back_to = new_active or active
        if back_to is not None and back_to in self._project.open_files:
            self.open_file(back_to)

    # --- editing -------------------------------------------------------------------------------

    def text_changed(self, path: Path, text: str) -> None:
        """The editor text changed: dirty while it differs from the version on disk."""
        if path in self._project.open_files:
            self._project.set_dirty(path, text != self._saved.get(path))

    def replace_text(self, path: Path, text: str) -> None:
        """An undoable programmatic edit that also updates the project's dirty state."""
        self._buffers.replace_text(path, text)
        self.text_changed(path, text)

    def replace_text_if_unchanged(
        self, path: Path, expected: str, text: str, done: Callable[[bool], None]
    ) -> None:
        def applied(success: bool) -> None:
            current = self._buffers.text(path)
            if current is not None:
                self.text_changed(path, current)
            done(success)

        self._buffers.replace_text_if_unchanged(path, expected, text, applied)

    # --- saving --------------------------------------------------------------------------------

    def save(self, path: Path | None = None) -> bool:
        target = path or self._project.active_file
        if target is None:
            return True
        self._before_save(target)
        text = self._buffers.text(target)
        if text is None:
            return True
        try:
            self._files.write_text_atomic(target, text)
        except FileServiceError as exc:
            self._prompts.show_error(_("Не вдалося зберегти"), str(exc))
            return False
        self._saved[target] = text
        self._signatures[target] = self._files.signature(target)
        self._project.set_dirty(target, False)
        return True

    def save_all(self) -> bool:
        return all([self.save(path) for path in list(self._project.dirty_files)])

    def resolve_unsaved(self, paths: list[Path]) -> bool:
        """Ask about unsaved files; True means it is fine to continue."""
        if not paths:
            return True
        choice = self._prompts.ask_save_changes(sorted(p.name for p in paths))
        if choice is SaveChoice.CANCEL:
            return False
        if choice is SaveChoice.SAVE:
            return all([self.save(p) for p in paths])
        for path in paths:  # discard
            self._project.set_dirty(path, False)
        return True

    # --- the disk ------------------------------------------------------------------------------

    def refresh_from_disk(self, path: Path) -> str | None:
        """The new disk text of an open file another program changed, else None.

        Cheap when nothing changed (a stat). A deleted or unreadable file keeps its editor text.
        What to do with the new text (reload quietly, or warn about unsaved changes) is up to
        the caller; from now on it counts as the version on disk.
        """
        signature = self._files.signature(path)
        if signature is None or signature == self._signatures.get(path):
            return None
        self._signatures[path] = signature
        try:
            text = self._files.read_text(path)
        except FileServiceError:
            return None
        if text == self._saved.get(path):
            return None
        self._saved[path] = text
        return text

    def reload_from_disk(self, path: Path) -> None:
        """Drop the unsaved changes of ``path`` and show what is on disk."""
        if path not in self._project.open_files or path not in self._saved:
            return
        self._buffers.replace_text(path, self._saved[path])
        self._project.set_dirty(path, False)
