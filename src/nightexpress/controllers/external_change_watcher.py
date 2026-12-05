"""Files changed by other programs (git, cargo, another editor) while they are open.

The open files are polled: cheap for the few tabs there are, and it survives the atomic
renames editors save with. DocumentManager knows what was last on disk; this decides what the
user sees: a tab without unsaved changes is re-read quietly, one with unsaved changes is left
alone and the user is offered to re-read it (saving would overwrite the other version).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QObject, QTimer

from nightexpress.controllers.document_manager import DocumentManager
from nightexpress.i18n import _
from nightexpress.models.state import ProjectModel
from nightexpress.views.toast import ToastKind

EXTERNAL_CHECK_INTERVAL_MS = 1500


class ChangeNotices(Protocol):
    """How the user hears about a change; MainWindow, or a fake in tests."""

    def show_message(self, text: str, timeout_ms: int = ...) -> None: ...

    def notify(
        self,
        title: str,
        text: str = ...,
        kind: ToastKind = ...,
        action_text: str | None = ...,
        action: Callable[[], None] | None = ...,
    ) -> object: ...


class ExternalChangeWatcher(QObject):
    def __init__(
        self,
        documents: DocumentManager,
        project: ProjectModel,
        notices: ChangeNotices,
        relative: Callable[[Path], str],
        parent: QObject | None = None,
        interval_ms: int = EXTERNAL_CHECK_INTERVAL_MS,
    ) -> None:
        """``relative`` names a file for the user (its path inside the project)."""
        super().__init__(parent)
        self._documents = documents
        self._project = project
        self._notices = notices
        self._relative = relative
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.check)
        if interval_ms > 0:
            self._timer.start()

    def check(self) -> None:
        """Pick up open files that another program changed on disk."""
        for path in list(self._documents.open_files):
            text = self._documents.refresh_from_disk(path)
            if text is None:
                continue
            if not self._project.is_dirty(path):
                self._documents.replace_text(path, text)
                self._notices.show_message(_("{name} оновлено з диска").format(name=path.name))
            elif self._documents.text(path) == text:
                self._project.set_dirty(path, False)
            else:
                self._notices.notify(
                    _("Файл змінено на диску"),
                    _(
                        "{path} змінила інша програма, а тут є незбережені зміни. Збереження "
                        "замінить версію з диска."
                    ).format(path=self._relative(path)),
                    ToastKind.WARNING,
                    _("Перечитати з диска"),
                    lambda p=path: self._documents.reload_from_disk(p),
                )
