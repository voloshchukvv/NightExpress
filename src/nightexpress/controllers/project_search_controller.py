"""Background project search; replacements preserve open buffers and detect stale previews."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from nightexpress.controllers.project_controller import ProjectController
from nightexpress.i18n import N_, _
from nightexpress.models.entities.search import SearchFile, SearchResult
from nightexpress.models.state import ProjectModel
from nightexpress.services.project_search import (
    ReplaceResult,
    replace_on_disk,
    replaced_text,
    search_project,
)
from nightexpress.views.dialogs.project_search_dialog import ProjectSearchDialog
from nightexpress.views.main_window import MainWindow
from nightexpress.views.toast import ToastKind

log = logging.getLogger(__name__)


class _Emitter(QObject):
    done = Signal(int, str, object, str)


class _Task(QRunnable):
    def __init__(self, token: int, kind: str, work: Callable, emitter: _Emitter) -> None:
        super().__init__()
        self.token, self.kind, self.work, self.emitter = token, kind, work, emitter

    def run(self) -> None:
        result, error = None, ""
        try:
            result = self.work()
        except Exception as exc:
            log.exception("project search job failed")
            error = str(exc)
        with contextlib.suppress(RuntimeError):
            self.emitter.done.emit(self.token, self.kind, result, error)


class ProjectSearchController(QObject):
    finished = Signal()

    def __init__(
        self, window: MainWindow, project: ProjectModel, projects: ProjectController
    ) -> None:
        super().__init__(window)
        self._window, self._project, self._projects = window, project, projects
        self.dialog = ProjectSearchDialog(window)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._emitter = _Emitter(self)
        self._emitter.done.connect(self._on_done)
        self._token = 0
        self._cancel = Event()
        self._result: SearchResult | None = None
        self._replacing = False
        self._open_replacements: tuple[SearchFile, ...] = ()
        self._replacement = ""
        self._root: Path | None = None
        self._debounce = QTimer(self, singleShot=True, interval=300)
        self._debounce.timeout.connect(self.search)
        window.project_search_requested.connect(self.show)
        project.config_changed.connect(self._project_changed)
        window.editor_tabs.content_changed.connect(lambda *_: self.invalidate())
        self.dialog.options_changed.connect(self._options_changed)
        self.dialog.search_requested.connect(self.search)
        self.dialog.replace_requested.connect(self.replace_matches)
        self.dialog.match_activated.connect(self.reveal)
        self.dialog.cancel_requested.connect(self.cancel)
        self.dialog.closed.connect(self._dialog_closed)

    def show(self, replacing: bool = False) -> None:
        if self._project.config is not None:
            self.dialog.open_search(replacing)

    def cancel(self) -> None:
        self._cancel.set()
        self._debounce.stop()
        if not self._replacing:
            self._token += 1
            self.dialog.set_busy(False)
            self.dialog.invalidate()
            self.dialog.set_status(N_("Пошук зупинено."))

    def invalidate(self) -> None:
        if not self._replacing:
            self._cancel.set()
            self._token += 1
        self._result = None
        self.dialog.invalidate()
        if self.dialog.isVisible() and not self._replacing:
            self._debounce.start()

    def _dialog_closed(self) -> None:
        # Closing stops a search, but a replacement runs to the end: stopping it halfway would
        # leave the project partly replaced. "Stop" still cancels it explicitly.
        if not self._replacing:
            self.cancel()

    def _options_changed(self) -> None:
        self.cancel()
        self.invalidate()

    def _project_changed(self, config) -> None:
        root = config.root_path if config is not None else None
        if root is not None and root == self._root:
            return  # the same project with another board: its files did not change
        self._root = root
        self.cancel()
        self._token += 1
        self._replacing = False
        self._open_replacements = ()
        self._result = None
        self.dialog.results.clear()
        self.dialog.set_busy(False)
        self.dialog.invalidate()
        self.dialog.hide()

    def search(self) -> None:
        config = self._project.config
        if config is None or self._replacing:
            return
        self.cancel()
        query = self.dialog.query_options()
        self._result = None
        self.dialog.results.clear()
        if not query.text:
            self.dialog.set_status(N_("Введіть текст для пошуку."))
            return
        self._cancel = Event()
        cancelled = self._cancel.is_set
        buffers = {
            path: text
            for path in self._project.open_files
            if (text := self._window.editor_tabs.text(path)) is not None
        }
        root = config.root_path
        self.dialog.set_busy(True)
        self.dialog.set_status(N_("Пошук…"))
        self._pool.start(
            _Task(
                self._token,
                "search",
                lambda: search_project(root, query, buffers, cancelled),
                self._emitter,
            )
        )

    def reveal(self, path: Path, line: int, column: int) -> None:
        if self._projects.open_file(path):
            self._window.editor_tabs.reveal(path, line, column)

    def replace_matches(self, all_matches: bool = True) -> None:
        result = self._result
        if result is None or self._replacing or result.query != self.dialog.query_options():
            return
        files = result.files
        if all_matches:
            if result.truncated or not result.count:
                return
        else:
            selected = self.dialog.selected_match()
            if selected is None:
                return
            file_index, match_index = selected
            file = files[file_index]
            files = (replace(file, matches=(file.matches[match_index],)),)
        opened = set(self._project.open_files)
        for file in files:
            if file.path in opened and self._window.editor_tabs.text(file.path) != file.text:
                self.invalidate()
                self.dialog.set_status(N_("Вкладки змінилися. Запустіть пошук знову."))
                return
        if all_matches and not self._window.ask_confirm(
            _("Заміна в проєкті"),
            _("Замінити {matches} збігів у {files} файлах?").format(
                matches=sum(len(f.matches) for f in files), files=len(files)
            ),
            _("Замінити все"),
            _("Відкриті вкладки залишаться незбереженими; інші файли буде записано на диск."),
        ):
            return
        self._debounce.stop()
        self._replacing = True
        self._replacement = self.dialog.replacement.text()
        self._open_replacements = tuple(f for f in files if f.path in opened)
        closed = tuple(f for f in files if f.path not in opened)
        replacement = self._replacement
        self._cancel = Event()
        cancelled = self._cancel.is_set
        self.dialog.set_busy(True, replacing=True)
        self.dialog.set_status(N_("Заміна…"))
        self._pool.start(
            _Task(
                self._token,
                "replace",
                lambda: replace_on_disk(result.root, closed, replacement, cancelled),
                self._emitter,
            )
        )

    def _on_done(self, token: int, kind: str, result, error: str) -> None:
        if token != self._token:
            if kind == "replace" and isinstance(result, ReplaceResult) and result.files:
                self._window.notify(
                    _("Заміна в попередньому проєкті"),
                    _("Записано файлів: {files}.").format(files=result.files),
                    ToastKind.WARNING,
                )
            return
        if kind == "replace":
            if not isinstance(result, ReplaceResult):
                result = ReplaceResult(error=error)
            self._apply_open(token, result, 0, False)
            return
        self.dialog.set_busy(False)
        if error:
            self.dialog.set_status(lambda: error)
        else:
            self._result = result
            self.dialog.show_results(result)
        self.finished.emit()

    def _apply_open(self, token: int, result: ReplaceResult, index: int, conflict: bool) -> None:
        if token != self._token:
            return
        if self._cancel.is_set():
            result = replace(result, cancelled=True)
        if not result.error and not result.cancelled:
            while index < len(self._open_replacements):
                file = self._open_replacements[index]
                text = replaced_text(file, self._replacement)
                if text != file.text:
                    break
                index += 1
            if index < len(self._open_replacements):
                file = self._open_replacements[index]

                def applied(success: bool) -> None:
                    updated = (
                        replace(
                            result,
                            files=result.files + 1,
                            matches=result.matches + len(file.matches),
                        )
                        if success
                        else result
                    )
                    QTimer.singleShot(
                        0,
                        lambda: self._apply_open(
                            token, updated, index + 1, conflict or not success
                        ),
                    )

                self._projects.replace_file_text_if_unchanged(file.path, file.text, text, applied)
                return
        self._open_replacements = ()
        self._projects.check_external_changes()
        self._replacing = False
        self._result = None
        self.dialog.set_busy(False)
        self.dialog.results.clear()
        self.dialog.invalidate()

        def summary() -> str:
            text = _("Замінено збігів: {matches}; файлів: {files}.").format(
                matches=result.matches,
                files=result.files,
            )
            if result.error or conflict:
                text += " " + (result.error or _("Вкладки змінилися. Запустіть пошук знову."))
            elif result.cancelled:
                text += " " + _("Заміни зупинено.")
            return text

        self.dialog.set_status(summary)
        if not self.dialog.isVisible():
            self._window.notify(
                _("Заміна в проєкті"),
                summary(),
                (
                    ToastKind.WARNING
                    if result.error or conflict or result.cancelled
                    else ToastKind.SUCCESS
                ),
            )
        self.finished.emit()
