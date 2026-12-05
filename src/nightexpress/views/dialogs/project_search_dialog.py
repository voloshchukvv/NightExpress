"""Modeless project search with a grouped, navigable replacement preview."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nightexpress.i18n import N_, Text, _, live
from nightexpress.models.entities.search import SearchQuery, SearchResult


class ProjectSearchDialog(QDialog):
    search_requested = Signal()
    options_changed = Signal()
    replace_requested = Signal(bool)  # only the selected match, or all results
    match_activated = Signal(object, int, int)
    cancel_requested = Signal()  # the "Stop" button
    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        live(self.setWindowTitle, N_("Пошук у проєкті"))
        self.setModal(False)
        self.resize(900, 600)
        self.setMinimumSize(650, 400)
        self.query = QLineEdit(self)
        self.query.setClearButtonEnabled(True)
        live(self.query.setPlaceholderText, N_("Текст для пошуку…"))
        self.replacement = QLineEdit(self)
        live(self.replacement.setPlaceholderText, N_("Замінити на…"))
        self.search_button = QPushButton(self)
        live(self.search_button.setText, N_("Знайти"))
        self.search_button.setProperty("buttonRole", "primary")
        self.search_button.clicked.connect(self.search_requested)
        self.query.returnPressed.connect(self.search_requested)
        self.case_sensitive = QCheckBox(self)
        live(self.case_sensitive.setText, N_("Враховувати регістр"))
        self.whole_word = QCheckBox(self)
        live(self.whole_word.setText, N_("Лише цілі слова"))
        self.include = QLineEdit(self)
        live(self.include.setPlaceholderText, N_("Шукати у файлах: *.rs, *.toml"))
        self.exclude = QLineEdit(self)
        live(self.exclude.setPlaceholderText, N_("Виключити: Cargo.lock, generated/*"))
        for field in (self.query, self.include, self.exclude):
            field.textChanged.connect(self.options_changed)
        for field in (self.case_sensitive, self.whole_word):
            field.toggled.connect(self.options_changed)
        grid = QGridLayout()
        grid.addWidget(self.query, 0, 0, 1, 2)
        grid.addWidget(self.search_button, 0, 2)
        grid.addWidget(self.replacement, 1, 0, 1, 3)
        grid.addWidget(self.case_sensitive, 2, 0)
        grid.addWidget(self.whole_word, 2, 1)
        grid.addWidget(self.include, 3, 0, 1, 3)
        grid.addWidget(self.exclude, 4, 0, 1, 3)
        self.scope = QLabel(self)
        self.scope.setObjectName("mutedText")
        self.scope.setWordWrap(True)
        live(
            self.scope.setText,
            N_("Пошук враховує незбережені вкладки. Теки збірки й службові теки пропускаються."),
        )
        self.status = QLabel(self)
        self.status.setWordWrap(True)
        self.results = QTreeWidget(self)
        self.results.setColumnCount(2)
        self.results.setHeaderHidden(True)
        self.results.setUniformRowHeights(True)
        self.results.setColumnWidth(0, 220)
        self.results.itemActivated.connect(self._activate)
        self.replace_one = QPushButton(self)
        live(self.replace_one.setText, N_("Замінити збіг"))
        self.replace_one.clicked.connect(lambda: self.replace_requested.emit(False))
        self.replace_all = QPushButton(self)
        live(self.replace_all.setText, N_("Замінити все"))
        self.replace_all.clicked.connect(lambda: self.replace_requested.emit(True))
        self.stop_button = QPushButton(self)
        live(self.stop_button.setText, N_("Зупинити"))
        self.stop_button.clicked.connect(self.cancel_requested)
        self.close_button = QPushButton(self)
        live(self.close_button.setText, N_("Закрити"))
        self.close_button.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addWidget(self.replace_one)
        buttons.addWidget(self.replace_all)
        buttons.addStretch()
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.addLayout(grid)
        layout.addWidget(self.scope)
        layout.addWidget(self.status)
        layout.addWidget(self.results, 1)
        layout.addLayout(buttons)
        self.set_busy(False)
        self.invalidate()

    def query_options(self) -> SearchQuery:
        return SearchQuery(
            self.query.text(),
            self.case_sensitive.isChecked(),
            self.whole_word.isChecked(),
            self.include.text(),
            self.exclude.text(),
        )

    def open_search(self, replace: bool = False) -> None:
        self.replacement.setVisible(replace)
        self.replace_one.setVisible(replace)
        self.replace_all.setVisible(replace)
        self.show()
        self.raise_()
        self.activateWindow()
        self.query.setFocus()
        self.query.selectAll()

    def invalidate(self) -> None:
        self.replace_one.setEnabled(False)
        self.replace_all.setEnabled(False)

    def set_status(self, text: Text) -> None:
        live(self.status.setText, text)

    def set_busy(self, busy: bool, replacing: bool = False) -> None:
        self.stop_button.setEnabled(busy)
        self.search_button.setEnabled(not busy)
        for field in (
            self.query,
            self.replacement,
            self.include,
            self.exclude,
            self.case_sensitive,
            self.whole_word,
        ):
            field.setEnabled(not replacing)
        if busy:
            self.invalidate()

    def show_results(self, result: SearchResult) -> None:
        self.results.clear()
        for file_index, file in enumerate(result.files):
            relative = file.path.relative_to(result.root)
            parent = QTreeWidgetItem(self.results, [f"{relative} ({len(file.matches)})"])
            parent.setToolTip(0, str(file.path))
            for match_index, match in enumerate(file.matches):
                child = QTreeWidgetItem(parent, [f"{match.line}:{match.column}", match.preview])
                child.setData(0, Qt.ItemDataRole.UserRole, (file_index, match_index))
                child.setData(1, Qt.ItemDataRole.UserRole, file.path)
            parent.setExpanded(True)
        if result.files:
            self.results.setCurrentItem(self.results.topLevelItem(0).child(0))

        def summary() -> str:
            text = _("Збігів: {matches}; файлів: {files}; пропущено: {skipped}.").format(
                matches=result.count,
                files=len(result.files),
                skipped=result.skipped,
            )
            if result.truncated:
                text += " " + _("Досягнуто ліміт пошуку. Звузьте запит перед заміною всіх збігів.")
            return text

        self.set_status(summary)
        self.replace_one.setEnabled(result.count > 0)
        self.replace_all.setEnabled(result.count > 0 and not result.truncated)

    def selected_match(self) -> tuple[int, int] | None:
        item = self.results.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None

    def _activate(self, item: QTreeWidgetItem, _column: int) -> None:
        path = item.data(1, Qt.ItemDataRole.UserRole)
        if isinstance(path, Path):
            line, column = map(int, item.text(0).split(":"))
            self.match_activated.emit(path, line, column)

    def reject(self) -> None:
        self.closed.emit()
        super().reject()
