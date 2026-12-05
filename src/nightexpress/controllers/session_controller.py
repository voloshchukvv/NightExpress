"""The editor session of a project (U8.2): open tabs, the active one and cursor positions.

Remembered per project root when the project closes or the app quits, and restored on the next
visit. Plain Python: ProjectController wires the editor's cursor signal to ``cursor_moved``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from nightexpress.controllers.document_manager import DocumentManager
from nightexpress.models.state import ProjectModel


class EditorNavigation(Protocol):
    def reveal(self, path: Path, line: int, column: int = 1) -> None: ...


class SessionStore(Protocol):
    """SettingsStore, or a dict-backed fake in tests."""

    def project_session(self, project: Path) -> dict[str, Any]: ...

    def set_project_session(self, project: Path, session: dict[str, Any]) -> None: ...


class SessionController:
    def __init__(
        self,
        project: ProjectModel,
        documents: DocumentManager,
        editor: EditorNavigation,
        store: SessionStore,
    ) -> None:
        self._project = project
        self._documents = documents
        self._editor = editor
        self._store = store
        self._cursors: dict[Path, tuple[int, int]] = {}  # last cursor position per open file

    def cursor(self, path: Path) -> tuple[int, int] | None:
        return self._cursors.get(path)

    def cursor_moved(self, line: int, column: int) -> None:
        active = self._project.active_file
        if active is not None:
            self._cursors[active] = (line, column)

    def file_moved(self, old: Path, new: Path) -> None:
        """A renamed tab keeps its place in the file under the new name."""
        cursor = self._cursors.pop(old, None)
        if cursor is not None:
            self._editor.reveal(new, *cursor)
            self._cursors[new] = cursor

    def save(self) -> None:
        config = self._project.config
        if config is None:
            return
        root = config.root_path

        def relative(path: Path) -> str | None:
            return path.relative_to(root).as_posix() if path.is_relative_to(root) else None

        opened = [r for p in self._project.open_files if (r := relative(p)) is not None]
        active = self._project.active_file
        self._store.set_project_session(
            root,
            {
                "open": opened,
                "active": relative(active) if active is not None else None,
                "cursors": {
                    r: list(self._cursors[p])
                    for p in self._project.open_files
                    if p in self._cursors and (r := relative(p)) is not None
                },
            },
        )

    def clear(self) -> None:
        """The project closed: its cursors are saved, or no longer needed."""
        self._cursors.clear()

    def restore(self, root: Path) -> bool:
        """Reopen the tabs of the last visit; False when there is nothing to restore."""
        session = self._store.project_session(root)
        opened = [
            root / r
            for r in session.get("open", [])
            if isinstance(r, str)
            and (root / r).is_file()
            and (root / r).resolve().is_relative_to(root.resolve())
        ]
        opened = [path for path in opened if self._documents.open_file(path)]
        if not opened:
            return False
        cursors = session.get("cursors", {})
        active = session.get("active")
        target = (
            root / active if isinstance(active, str) and (root / active) in opened else opened[-1]
        )
        self._documents.open_file(target)
        position = (
            cursors.get(target.relative_to(root).as_posix()) if isinstance(cursors, dict) else None
        )
        if (
            isinstance(position, list)
            and len(position) == 2
            and all(isinstance(v, int) and v > 0 for v in position)
        ):
            self._editor.reveal(target, position[0], position[1])
        return True
