"""Project → Add module: choose a module and its pins, see how to wire it and what will
change.

The dialog only shows; the controller makes the plan for the chosen module and pins
(``show_plan``) or says why it cannot be added (``show_problem``). The bus rows of the wiring
(SCL/SDA, SCK/MOSI) are lists of the pins the chip allows, the control lines of an SPI module
(CS, DC, RESET) lists of its GPIO: a change asks the controller for a new plan (``pins_changed``).
A module wired to the second pin of a bus alone (a WS2812 strip: MOSI, no SCK) gets every such pin
of every bus to choose from.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nightexpress.i18n import N_, _, live
from nightexpress.models.entities import GpioPinChoice, I2cPinChoice, SpiPinChoice
from nightexpress.views.theme import palette

PinChoice = I2cPinChoice | SpiPinChoice | GpioPinChoice
# A bus: the first pin chosen picks which second pins fit (SCL -> SDA, SCK -> MOSI).
_BUS_ROLES = {"scl": "sda", "sck": "mosi"}
_SECOND_ROLES = {second: first for first, second in _BUS_ROLES.items()}
# Any GPIO output will do (and every pin of a module on plain GPIO).
_GPIO_ROLES = ("cs", "dc", "rst")


class ModuleDialog(QDialog):
    module_selected = Signal(str)  # module id
    pins_changed = Signal(object)  # I2cPinChoice or SpiPinChoice

    def __init__(self, modules: Sequence[tuple[str, str]], parent: QWidget | None = None):
        """``modules``: (id, name) in the order to show."""
        super().__init__(parent)
        live(self.setWindowTitle, N_("Додати модуль"))
        self.resize(800, 520)

        self.list = QListWidget(self)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for module_id, name in modules:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, module_id)
            self.list.addItem(item)
        # Wide enough for the longest name as the theme draws it, and the scroll bar.
        self.list.ensurePolished()
        scroll_bar = self.list.verticalScrollBar().sizeHint().width()
        frame = 2 * self.list.frameWidth()
        self.list.setFixedWidth(max(200, self.list.sizeHintForColumn(0) + scroll_bar + frame + 8))

        self.title = QLabel(self)
        self.title.setObjectName("sectionTitle")
        self.description = QLabel(self)
        self.description.setWordWrap(True)
        self.wiring_title = QLabel(self)
        live(self.wiring_title.setText, N_("Підключення"))
        self.wiring_title.setObjectName("targetSection")
        self.wiring = QGridLayout()
        self.wiring.setHorizontalSpacing(10)
        self.wiring.setVerticalSpacing(6)
        self.wiring.setColumnStretch(3, 1)
        self._wiring_cells: list[QWidget] = []
        self._choices: list[PinChoice] = []
        self._gpio: list[str] = []
        self._current: PinChoice | None = None
        self._shown: set[str] = set()  # the roles in the wiring shown
        self.pin_combos: dict[str, QComboBox] = {}  # role ("scl", "cs"…) -> its list
        self.changes_title = QLabel(self)
        live(self.changes_title.setText, N_("Що зміниться в проєкті"))
        self.changes_title.setObjectName("targetSection")
        self.changes = QLabel(self)
        self.changes.setObjectName("mutedText")
        self.changes.setWordWrap(True)
        self.problem = QLabel(self)
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(f"color: {palette.ERROR}")

        details = QVBoxLayout()
        details.setSpacing(10)
        details.addWidget(self.title)
        details.addWidget(self.description)
        details.addSpacing(6)
        details.addWidget(self.wiring_title)
        details.addLayout(self.wiring)
        details.addSpacing(6)
        details.addWidget(self.changes_title)
        details.addWidget(self.changes)
        details.addWidget(self.problem)
        details.addStretch(1)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.add_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        live(self.add_button.setText, N_("Додати"))
        palette.set_button_role(self.add_button, "primary")
        live(self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText, N_("Скасувати"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        body = QHBoxLayout()
        body.setSpacing(18)
        body.addWidget(self.list)
        body.addLayout(details, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(self.buttons)

        self.list.currentItemChanged.connect(self._on_current_changed)
        if self.list.count():
            self.list.setCurrentRow(0)

    @property
    def module_id(self) -> str | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    @property
    def scl_combo(self) -> QComboBox | None:
        return self.pin_combos.get("scl")

    @property
    def sda_combo(self) -> QComboBox | None:
        return self.pin_combos.get("sda")

    def set_pin_choices(
        self, choices: Sequence[PinChoice], current: PinChoice, gpio: Sequence[str] = ()
    ) -> None:
        """The ways the chip can wire the bus, the one shown and the GPIO for the control lines
        of an SPI module; call before show_plan."""
        self._choices, self._current, self._gpio = list(choices), current, list(gpio)

    def show_plan(
        self,
        title: str,
        description: str,
        wiring: Sequence[tuple[str, str, str | None]],
        changed_files: Sequence[str],
        created_files: Sequence[str],
    ) -> None:
        """``wiring``: (module pin, board pin, role); rows with a role become pin lists."""
        self.title.setText(title)
        self.description.setText(description)
        self._show_wiring(wiring)
        lines = [_("Новий файл: {path}").format(path=path) for path in created_files]
        lines += [_("Зміниться: {path}").format(path=path) for path in changed_files]
        self.changes.setText("<br>".join(lines))
        self.problem.hide()
        self.add_button.setEnabled(True)

    def show_problem(
        self,
        title: str,
        description: str,
        problem: str,
        wiring: Sequence[tuple[str, str, str | None]] = (),
    ) -> None:
        """Why it cannot be added; ``wiring`` keeps the pin lists, so other pins can be chosen."""
        self.title.setText(title)
        self.description.setText(description)
        self._show_wiring(wiring)
        self.changes.setText("")
        self.problem.setText(problem)
        self.problem.show()
        self.add_button.setEnabled(False)

    def _show_wiring(self, wiring: Sequence[tuple[str, str, str | None]]) -> None:
        for cell in self._wiring_cells:
            self.wiring.removeWidget(cell)
            cell.hide()
            cell.deleteLater()  # a list may be the sender of the signal that got us here
        self._wiring_cells = []
        self.pin_combos = {}
        self._shown = {role for _module_pin, _board_pin, role in wiring if role is not None}
        for row, (module_pin, board_pin, role) in enumerate(wiring):
            target: QWidget
            if role is not None and self._can_choose(role):
                target = self._pin_combo(role)
            else:
                target = QLabel(board_pin, self)
            cells = (QLabel(module_pin, self), QLabel("→", self), target)
            cells[0].setObjectName("wiringPin")
            cells[1].setObjectName("mutedText")
            for column, cell in enumerate(cells):
                self.wiring.addWidget(cell, row, column)
            self._wiring_cells.extend(cells)
        self.wiring_title.setVisible(bool(wiring))

    def _any_gpio(self, role: str) -> bool:
        return role in _GPIO_ROLES or isinstance(self._current, GpioPinChoice)

    def _can_choose(self, role: str) -> bool:
        if self._current is None:
            return False
        if self._any_gpio(role):
            return bool(self._gpio)
        return (role in _BUS_ROLES or role in _SECOND_ROLES) and len(self._choices) > 1

    @staticmethod
    def _pin(choice: PinChoice, role: str) -> str:
        if isinstance(choice, GpioPinChoice):
            return choice.pin(role)
        return getattr(choice, f"{role}_pin")

    def _pin_combo(self, role: str) -> QComboBox:
        current = self._current
        assert current is not None
        combo = QComboBox(self)
        combo.setMinimumWidth(150)
        pins: list[tuple[str, str]]
        if self._any_gpio(role):
            pins = [(pin, "GPIO") for pin in self._gpio]
            selected = (self._pin(current, role), "GPIO")
            if selected not in pins:
                pins.insert(0, selected)
        elif role in _BUS_ROLES:
            pins = list(dict.fromkeys((self._pin(c, role), c.peripheral) for c in self._choices))
            selected = (self._pin(current, role), current.peripheral)
        else:
            first = _SECOND_ROLES[role]
            pins = list(
                dict.fromkeys(
                    (self._pin(c, role), c.peripheral)
                    for c in self._choices
                    if first not in self._shown
                    or (c.peripheral, self._pin(c, first))
                    == (current.peripheral, self._pin(current, first))
                )
            )
            selected = (self._pin(current, role), current.peripheral)
        self.pin_combos[role] = combo
        for pin, peripheral in pins:
            label = pin if peripheral == "GPIO" else f"{pin} · {peripheral}"
            combo.addItem(label, (pin, peripheral))
        combo.setCurrentIndex(pins.index(selected) if selected in pins else 0)
        combo.activated.connect(lambda _i, r=role, c=combo: self._on_pin_chosen(r, c))
        return combo

    def _on_pin_chosen(self, role: str, combo: QComboBox) -> None:
        pin, peripheral = combo.currentData()
        current = self._current
        assert current is not None
        if isinstance(current, GpioPinChoice):
            chosen = current.with_pin(role, pin)
        elif role in _GPIO_ROLES:
            chosen = dataclasses.replace(current, **{f"{role}_pin": pin})
        else:
            first = role if role in _BUS_ROLES else _SECOND_ROLES[role]
            second = _BUS_ROLES[first]
            if role == first:
                same = [
                    c
                    for c in self._choices
                    if (c.peripheral, self._pin(c, first)) == (peripheral, pin)
                ]
                # Keep the second pin when it still fits, else the first one that does.
                bus = next(
                    (c for c in same if self._pin(c, second) == self._pin(current, second)),
                    same[0],
                )
            else:
                any_first = first not in self._shown  # MOSI alone: SCK goes with the bus
                fits = [
                    c
                    for c in self._choices
                    if (c.peripheral, self._pin(c, second)) == (peripheral, pin)
                    and (any_first or self._pin(c, first) == self._pin(current, first))
                ]
                # The first pin, not wired (MOSI alone), may change with the bus.
                bus = next(
                    (c for c in fits if self._pin(c, first) == self._pin(current, first)), fits[0]
                )
            # The bus pins come from the choice (with MISO, which goes with SCK/MOSI); the
            # control lines (SPI) stay as they were.
            pins = {f"{first}_pin": self._pin(bus, first), f"{second}_pin": self._pin(bus, second)}
            if isinstance(bus, SpiPinChoice):
                pins["miso_pin"] = bus.miso_pin
            chosen = dataclasses.replace(current, peripheral=bus.peripheral, **pins)
        if chosen != current:
            self._current = chosen
            self.pins_changed.emit(chosen)

    @property
    def pins(self) -> PinChoice | None:
        return self._current

    def _on_current_changed(self, current: QListWidgetItem | None, _previous: object) -> None:
        if current is not None:
            self.module_selected.emit(current.data(Qt.ItemDataRole.UserRole))
