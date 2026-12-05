"""Board search + list + the chosen board's card (chip, clock, memory, what is on the board);
used by the new project wizard and the board chooser."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nightexpress.i18n import N_, _, live
from nightexpress.models.entities import (
    BoardDefinition,
    BoardFeature,
    ChipDefinition,
    FeatureKind,
    SupportStatus,
)
from nightexpress.views.theme import palette

CARD_WIDTH = 330

# What is on the board: {value} is the size, the name or the connector from the catalog.
FEATURE_TEXTS = {
    FeatureKind.SPI_FLASH: N_("SPI-флеш {value}"),
    FeatureKind.QSPI_FLASH: N_("QSPI-флеш {value}"),
    FeatureKind.EXTERNAL_FLASH: N_("Зовнішній флеш {value}"),
    FeatureKind.SDRAM: N_("SDRAM {value}"),
    FeatureKind.DISPLAY: N_("Дисплей {value}"),
    FeatureKind.MICROSD: N_("Слот microSD"),
    FeatureKind.USB: N_("USB: {value}"),
    FeatureKind.CRYSTAL: N_("Кварц {value} МГц"),
    FeatureKind.STLINK: N_("Вбудований ST-Link"),
    FeatureKind.RADIO: N_("Радіо: {value}"),
    FeatureKind.RTC_BATTERY: N_("Батарейка для годинника (RTC)"),
    FeatureKind.LCD_CONNECTOR: N_("Роз'єм для LCD"),
}

SearchFunction = Callable[[str], list[BoardDefinition]]


def feature_text(feature: BoardFeature) -> str:
    return _(FEATURE_TEXTS[feature.kind]).format(value=feature.value).strip()


def core_name(core: str) -> str:
    """cortex-m0+ -> Cortex-M0+."""
    return "-".join(part.capitalize() for part in core.split("-"))


def kilobytes(kb: int) -> str:
    """2048 -> "2 MB", 512 -> "512 KB": as the boards' own descriptions say it."""
    return f"{kb // 1024} MB" if kb >= 1024 and kb % 1024 == 0 else f"{kb} KB"


def describe_board(board: BoardDefinition, chip: ChipDefinition | None) -> str:
    """The card of a board (rich text): chip, core and clock, memory, what is on the board."""
    lines = [f"<div style='font-size:15px'><b>{escape(board.display_name)}</b></div>"]
    rows: list[tuple[str, str]] = []
    if chip is not None:
        rows.append((_("Чип"), chip.id))
        if pins := chip.package_pins:
            rows.append((_("Виводи"), str(pins)))
        rows.append(
            (
                _("Ядро"),
                _("{core}, до {mhz} МГц").format(
                    core=core_name(chip.core), mhz=chip.max_sysclk_hz // 1_000_000
                ),
            )
        )
        rows.append((_("Флеш (ROM)"), kilobytes(chip.flash_kb)))
        rows.append(("RAM", kilobytes(chip.ram_kb)))
    if board.features:
        rows.append((_("На платі"), "<br>".join(escape(feature_text(f)) for f in board.features)))
    if rows:
        cells = "".join(
            f"<tr><td style='padding:3px 12px 3px 0; color:{palette.TEXT_MUTED}' valign='top'>"
            f"{label}</td><td style='padding:3px 0'>{value}</td></tr>"
            for label, value in rows
        )
        lines.append(f"<table cellspacing='0'>{cells}</table>")
    if board.status is SupportStatus.EXPERIMENTAL:
        lines.append(
            f"<div style='color:{palette.TEXT_MUTED}'><i>"
            + _("Плата ще не перевірена на залізі.")
            + "</i></div>"
        )
    return "".join(lines)


class BoardPicker(QWidget):
    board_changed = Signal(object)  # board id or None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._boards: list[BoardDefinition] = []
        self._chips: Mapping[str, ChipDefinition] = {}
        self._search: SearchFunction | None = None

        self.search_edit = QLineEdit(self)
        live(
            self.search_edit.setPlaceholderText,
            N_("Пошук: назва плати або маркування чипа (STM32F103C6T6A)"),
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_search)
        self.list = QListWidget(self)
        # Long names end with "…" rather than scroll sideways.
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.card = QFrame(self)
        self.card.setObjectName("boardCard")
        self.card.setFixedWidth(CARD_WIDTH)
        self.details = QLabel(self.card)
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.RichText)
        self.details.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.addWidget(self.details)
        card_layout.addStretch(1)
        self.empty_label = QLabel(self)
        live(self.empty_label.setText, N_("Плату не знайдено. Перевірте маркування на чипі."))
        self.empty_label.hide()

        boards = QVBoxLayout()
        boards.setSpacing(6)
        boards.addWidget(self.list, 1)
        boards.addWidget(self.empty_label)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addLayout(boards, 1)
        body.addWidget(self.card)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.search_edit)
        layout.addLayout(body, 1)

    def set_boards(
        self,
        boards: Iterable[BoardDefinition],
        chips: Mapping[str, ChipDefinition],
        search: SearchFunction | None = None,
    ) -> None:
        self._boards = list(boards)
        self._chips = chips
        self._search = search
        self._show(self._boards)

    @property
    def current_board_id(self) -> str | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def select(self, board_id: str) -> None:
        for row in range(self.list.count()):
            if self.list.item(row).data(Qt.ItemDataRole.UserRole) == board_id:
                self.list.setCurrentRow(row)
                return

    def _on_search(self, text: str) -> None:
        if not text.strip():
            self._show(self._boards)
        elif self._search is not None:
            self._show(self._search(text))
        else:
            needle = text.lower()
            self._show(
                [
                    b
                    for b in self._boards
                    if any(needle in name.lower() for name in (b.display_name, *b.nicknames))
                ]
            )

    def _show(self, boards: list[BoardDefinition]) -> None:
        previous = self.current_board_id
        self.list.clear()
        for board in boards:
            item = QListWidgetItem(board.display_name)
            item.setData(Qt.ItemDataRole.UserRole, board.id)
            self.list.addItem(item)
        self.empty_label.setVisible(not boards)
        if previous is not None:
            self.select(previous)
        if self.list.currentRow() < 0 and boards:
            self.list.setCurrentRow(0)
        if not boards:
            live(self.details.setText, lambda: "")
            self.board_changed.emit(None)

    def _on_current_changed(self, current: QListWidgetItem | None, _previous: object) -> None:
        board_id = current.data(Qt.ItemDataRole.UserRole) if current else None
        board = next((b for b in self._boards if b.id == board_id), None)
        chip = self._chips.get(board.chip_id) if board else None
        live(self.details.setText, lambda: describe_board(board, chip) if board else "")
        self.board_changed.emit(board_id)
