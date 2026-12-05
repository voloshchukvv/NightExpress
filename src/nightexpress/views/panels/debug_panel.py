"""The "Debug" tab: where the program stopped — the call stack on the left, the variables of the
chosen frame on the right (Locals, Registers…), opened one level at a time.

The panel only shows; the controller fills it (``show_stop``, ``show_scopes``) and answers
``frame_selected`` and ``variables_requested`` (the user opened a variable: its members are
asked for then, through ``show_children``).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nightexpress.i18n import N_, Text, _, live, on_change
from nightexpress.models.entities import DebugStop, Scope, StackFrame, Variable

IDLE_TEXT = N_(
    "Поставте точку зупинки кліком біля номера рядка й натисніть F5 — програма зупиниться на "
    "ній, а тут з'являться стек викликів і змінні."
)
RUNNING_TEXT = N_("Програма виконується. Пауза — F6.")

REFERENCE = Qt.ItemDataRole.UserRole  # the variables reference of a scope or a variable
LOADED = Qt.ItemDataRole.UserRole + 1  # its children are there
FRAME = Qt.ItemDataRole.UserRole


class DebugPanel(QWidget):
    frame_selected = Signal(object)  # StackFrame: show its variables and its line
    variables_requested = Signal(int)  # a reference: the user opened it

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DebugPanel")
        self.message = QLabel(self)
        self.message.setObjectName("mutedText")
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.stack = QListWidget(self)
        self.stack.setObjectName("debugStack")
        self.stack.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.stack.currentItemChanged.connect(self._on_frame_changed)

        self.variables = QTreeWidget(self)
        self.variables.setObjectName("debugVariables")
        self.variables.setColumnCount(3)
        self.variables.setUniformRowHeights(True)
        self.variables.itemExpanded.connect(self._on_expanded)
        header = self.variables.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        self.variables.setColumnWidth(0, 200)
        self.variables.setColumnWidth(2, 160)
        on_change(
            self.variables,
            lambda: self.variables.setHeaderLabels([_("Назва"), _("Значення"), _("Тип")]),
            "headers",
        )

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(self.variables)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setChildrenCollapsible(False)

        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.message)
        self.pages.addWidget(self.splitter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.addWidget(self.pages)
        self.show_message(IDLE_TEXT)

    # --- what is shown ----------------------------------------------------------------------

    def show_message(self, text: Text) -> None:
        """No stop to show: idle, starting or running."""
        live(self.message.setText, text)
        self.stack.clear()
        self.variables.clear()
        self.pages.setCurrentWidget(self.message)

    def show_stop(self, stop: DebugStop) -> None:
        """The stack of a stop; its top frame is selected and its scopes shown."""
        self.pages.setCurrentWidget(self.splitter)
        self.stack.blockSignals(True)
        self.stack.clear()
        for frame in stop.frames:
            item = QListWidgetItem(frame_text(frame), self.stack)
            item.setData(FRAME, frame)
            item.setToolTip(str(frame.path) if frame.path else frame.name)
            if frame.path is None:
                item.setForeground(self.palette().placeholderText())
        if stop.frames:
            self.stack.setCurrentRow(0)
        self.stack.blockSignals(False)
        self.show_scopes(stop.scopes)

    def show_scopes(self, scopes: Sequence[Scope]) -> None:
        self.variables.clear()
        for index, scope in enumerate(scopes):
            item = QTreeWidgetItem(self.variables, [scope.name, "", ""])
            item.setData(0, REFERENCE, scope.reference)
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            if index == 0:
                item.setExpanded(True)  # the locals: what the user looks for first

    def show_children(self, reference: int, variables: Sequence[Variable]) -> None:
        """The members of the scope or variable ``reference`` (answer to variables_requested)."""
        parent = self._item_for(reference)
        if parent is None:
            return
        parent.takeChildren()
        parent.setData(0, LOADED, True)
        for variable in variables:
            child = QTreeWidgetItem(parent, [variable.name, variable.value, variable.type])
            child.setToolTip(1, variable.value)
            child.setData(0, REFERENCE, variable.reference)
            if variable.has_children:
                child.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        if not variables:
            parent.setChildIndicatorPolicy(
                QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless
            )

    # --- internals --------------------------------------------------------------------------

    def _item_for(self, reference: int) -> QTreeWidgetItem | None:
        def search(item: QTreeWidgetItem) -> QTreeWidgetItem | None:
            if item.data(0, REFERENCE) == reference and not item.data(0, LOADED):
                return item
            for index in range(item.childCount()):
                if found := search(item.child(index)):
                    return found
            return None

        root = self.variables.invisibleRootItem()
        for index in range(root.childCount()):
            if found := search(root.child(index)):
                return found
        return None

    def _on_expanded(self, item: QTreeWidgetItem) -> None:
        reference = item.data(0, REFERENCE)
        if reference and not item.data(0, LOADED):
            self.variables_requested.emit(int(reference))

    def _on_frame_changed(self, current: QListWidgetItem | None, _previous: object) -> None:
        if current is not None:
            self.frame_selected.emit(current.data(FRAME))


def frame_text(frame: StackFrame) -> str:
    """``main — main.rs:23``; library and startup code have no source."""
    if frame.path is None:
        return frame.name
    return f"{short_name(frame.name)} — {Path(frame.path).name}:{frame.line}"


def short_name(function: str) -> str:
    """``blink::__cortex_m_rt_main`` -> ``main``: the user knows the function by its own name."""
    name = function.rsplit("::", 1)[-1]
    return "main" if name == "__cortex_m_rt_main" else name
