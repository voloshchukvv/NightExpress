"""ModuleController: Build → Add module — a module (MPU-6050…) joins the open project.

The dialog shows how to wire the chosen module to this board, with the pins the chip allows for
its bus (and, for an SPI display, the GPIO for its control lines) to choose from, and which files
change; on "Add" the driver is copied into the project and main.rs, Cargo.toml and
.cargo/config.toml are edited (services/modules.py). Open files are saved first, so nothing is
overwritten.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog

from nightexpress.i18n import _
from nightexpress.models.entities import (
    BoardDefinition,
    ChipPins,
    GpioPinChoice,
    SpiPinChoice,
)
from nightexpress.models.state import ProjectModel
from nightexpress.services.board_catalog import BoardCatalog
from nightexpress.services.file_service import FileService, FileServiceError
from nightexpress.services.modules import (
    MAIN_RS,
    InstallPlan,
    ModuleDefinition,
    ModuleError,
    PinChoice,
    apply,
    default_pins,
    existing_i2c_buses,
    load_modules,
    plan_install,
    read_main,
    used_pins,
    wiring_for,
)
from nightexpress.services.pin_catalog import load_chip_pins
from nightexpress.views.dialogs.module_dialog import ModuleDialog
from nightexpress.views.main_window import MainWindow
from nightexpress.views.toast import ToastKind

# SWDIO and SWCLK: as an output they would cut the ST-Link off.
SWD_PINS = frozenset({"PA13", "PA14"})
# The order of the groups in the dialog's list.
KIND_ORDER = {"sensor": 0, "display": 1, "light": 2}


class ModuleController(QObject):
    def __init__(
        self,
        window: MainWindow,
        project_model: ProjectModel,
        catalog: BoardCatalog,
        save_all: Callable[[], bool],
        refresh_files: Callable[[], None],
        open_file: Callable[[Path], object],
        is_busy: Callable[[], bool],
        files: FileService | None = None,
        definitions: list[ModuleDefinition] | None = None,
        chip_pins: dict[str, ChipPins] | None = None,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._project = project_model
        self._catalog = catalog
        self._save_all = save_all
        self._refresh_files = refresh_files
        self._open_file = open_file
        self._is_busy = is_busy
        self._files = files or FileService()
        self._modules = {p.id: p for p in definitions or load_modules()}
        self._chip_pins = chip_pins if chip_pins is not None else load_chip_pins()
        self.dialog: ModuleDialog | None = None
        window.add_module_requested.connect(self.open)

    def open(self) -> bool:
        """Show the dialog; True if a module was added."""
        config = self._project.config
        if config is None:
            return False
        if self._is_busy():
            self._window.show_message(
                _("Спершу дочекайтеся кінця збірки чи прошивання або зупиніть їх")
            )
            return False
        try:
            board = self._catalog.get_board(config.board_id)
        except KeyError:
            return False
        # Sensors, then displays, then lights; by name within each.
        shown = sorted(
            self._modules.values(), key=lambda p: (KIND_ORDER.get(p.kind, 9), p.name.lower())
        )
        dialog = ModuleDialog([(p.id, p.name) for p in shown], self._window)
        self.dialog = dialog
        dialog.module_selected.connect(lambda pid: self._select(dialog, config.path, board, pid))
        dialog.pins_changed.connect(
            lambda pins: self._show(dialog, config.path, board, dialog.module_id, pins)
        )
        if dialog.module_id is not None:
            self._select(dialog, config.path, board, dialog.module_id)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        module_id, pins = dialog.module_id, dialog.pins
        self.dialog = None
        dialog.deleteLater()
        if not accepted or module_id is None:
            return False
        return self.add(module_id, pins)

    def _workspace_root(self) -> Path | None:
        config = self._project.config
        return config.workspace_root if config is not None else None

    def pin_choices(
        self, board: BoardDefinition, current: PinChoice | None = None
    ) -> list[PinChoice]:
        """Every way the board's chip can wire the bus of ``current`` (default: I2C), from
        embassy's chip data; for SPI with the control lines of ``current``."""
        pins = self._chip_pins.get(self._catalog.chip_for(board).id)
        if pins is None:
            return []
        if isinstance(current, GpioPinChoice):
            return [current]  # no bus: each pin is chosen from the GPIO list
        if isinstance(current, SpiPinChoice):
            control = (current.cs_pin, current.dc_pin, current.rst_pin)
            return [
                SpiPinChoice(bus.peripheral, sck, mosi, *control, bus.miso_for(sck, mosi))
                for bus in pins.spi
                for sck, mosi in bus.pin_pairs()
            ]
        return pins.i2c_choices()

    def gpio(self, board: BoardDefinition) -> list[str]:
        """The GPIO of the board's chip that the control lines of an SPI module can use: all but
        the SWD pins, which the ST-Link needs to flash the board again."""
        pins = self._chip_pins.get(self._catalog.chip_for(board).id)
        return [pin for pin in pins.gpio if pin not in SWD_PINS] if pins is not None else []

    def initial_pins(
        self, project: Path, board: BoardDefinition, definition: ModuleDefinition
    ) -> PinChoice:
        """A bus another module already uses (they share it), else the board's usual one."""
        if definition.bus in ("spi", "gpio"):
            chip = self._chip_pins.get(self._catalog.chip_for(board).id)
            taken: frozenset[str] = frozenset()
            if definition.bus == "gpio":  # by default, pins main.rs does not use yet
                with contextlib.suppress(ModuleError, FileServiceError):
                    taken = used_pins(read_main(project, self._files))
            return default_pins(board, definition, chip, taken)
        try:
            buses = existing_i2c_buses(read_main(project, self._files))
        except (ModuleError, FileServiceError):
            buses = []
        return buses[0] if buses else default_pins(board, definition)

    def add(self, module_id: str, pins: PinChoice | None = None) -> bool:
        """Add the module to the open project (the dialog's "Add") on ``pins`` (default:
        what the dialog would offer first)."""
        config = self._project.config
        if config is None:
            return False
        definition = self._modules[module_id]
        if not self._save_all():
            return False  # main.rs on disk must be what the user sees
        try:
            board = self._catalog.get_board(config.board_id)
            pins = pins or self.initial_pins(config.path, board, definition)
            plan = plan_install(
                config.path, definition, board, self._files, pins, config.workspace_root
            )
            apply(config.path, plan, self._files)
        except (ModuleError, FileServiceError, KeyError) as exc:
            self._window.show_error(
                _("Не вдалося додати {name}").format(name=definition.name), str(exc)
            )
            return False
        self._refresh_files()
        self._open_file(config.path / MAIN_RS)
        self._report(plan)
        return True

    def _select(
        self, dialog: ModuleDialog, project: Path, board: BoardDefinition, pid: str
    ) -> None:
        definition = self._modules[pid]
        try:
            pins = self.initial_pins(project, board, definition)
        except ModuleError as exc:
            dialog.show_problem(definition.name, definition.description, str(exc))
            return
        choices = self.pin_choices(board, pins)
        gpio = self.gpio(board) if isinstance(pins, (SpiPinChoice, GpioPinChoice)) else []
        dialog.set_pin_choices(choices if pins in choices else [pins, *choices], pins, gpio)
        self._show(dialog, project, board, pid, pins)

    def _show(
        self,
        dialog: ModuleDialog,
        project: Path,
        board: BoardDefinition,
        pid: str | None,
        pins: PinChoice,
    ) -> None:
        if pid is None:
            return
        definition = self._modules[pid]
        try:
            plan = plan_install(
                project, definition, board, self._files, pins, self._workspace_root()
            )
        except (ModuleError, FileServiceError) as exc:
            dialog.show_problem(
                definition.name, definition.description, str(exc), wiring_for(definition, pins)
            )
            return
        dialog.show_plan(
            definition.name,
            definition.description,
            wiring_for(definition, pins),
            [str(c.path) for c in plan.changes if not c.created],
            [str(c.path) for c in plan.changes if c.created],
        )

    def _report(self, plan: InstallPlan) -> None:
        name = plan.definition.name
        wiring = ", ".join(f"{a} → {b}" for a, b in plan.wiring)
        if not plan.manual:
            if plan.definition.kind == "display":  # it shows its picture itself
                text = _(
                    "Підключіть модуль ({wiring}) і натисніть «Зібрати й прошити» через ST-Link: "
                    "зображення з'явиться на екрані модуля."
                )
            elif plan.definition.kind == "light":
                text = _(
                    "Підключіть модуль ({wiring}) і натисніть «Зібрати й прошити» через ST-Link: "
                    "світлодіоди модуля засвітяться."
                )
            else:
                text = _(
                    "Підключіть модуль ({wiring}) і натисніть «Зібрати й прошити» через ST-Link: "
                    "значення з'являться у вкладці RTT."
                )
            self._window.notify(
                _("{name} додано").format(name=name),
                text.format(wiring=wiring),
                ToastKind.SUCCESS,
            )
            return
        manual = plan.manual
        self._window.notify(
            _("{name} додано, але код треба вставити вручну").format(name=name),
            _(
                "У main.rs немає embassy_stm32::init або циклу loop, тож код налаштування й "
                "читання не вставлено. Скопіюйте його й вставте у main()."
            ),
            ToastKind.WARNING,
            _("Скопіювати код"),
            lambda: QGuiApplication.clipboard().setText(manual),
        )
