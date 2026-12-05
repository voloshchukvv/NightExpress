"""Build → Add module, end to end: the dialog, the files written, the message."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog, QLabel

from nightexpress.controllers.module_controller import ModuleController
from nightexpress.models.entities import (
    GpioPinChoice,
    I2cPinChoice,
    ProjectConfig,
    SpiPinChoice,
    UploadMethod,
)
from nightexpress.models.state import ProjectModel
from nightexpress.services.board_catalog import BoardCatalog
from nightexpress.services.project_generator import ProjectGenerator, make_context
from nightexpress.views.dialogs.module_dialog import ModuleDialog
from nightexpress.views.main_window import MainWindow

pytestmark = pytest.mark.ui

CATALOG = BoardCatalog.load()


class Env:
    def __init__(self, qtbot, dispose, tmp_path: Path, template: str = "blink") -> None:
        self.window = MainWindow("NightExpress", "0.1.0")
        dispose(self.window)
        board = CATALOG.get_board("stm32f103c6-minimal")
        self.folder = tmp_path / "demo"
        context = make_context("demo", board, CATALOG.chip_for(board))
        ProjectGenerator().generate(template, self.folder, context)
        self.project = ProjectModel()
        self.project.open_project(
            ProjectConfig(self.folder, "demo", board.id, UploadMethod.PROBE_RS)
        )
        self.saved = 0
        self.opened: list[Path] = []
        self.busy = False
        self.controller = ModuleController(
            self.window,
            self.project,
            CATALOG,
            save_all=self._save_all,
            refresh_files=lambda: None,
            open_file=self.opened.append,
            is_busy=lambda: self.busy,
        )

    def _save_all(self) -> bool:
        self.saved += 1
        return True


def test_adding_the_mpu6050(qtbot, dispose, tmp_path: Path, monkeypatch) -> None:
    env = Env(qtbot, dispose, tmp_path)
    shown: list[ModuleDialog] = []

    def answer(dialog: ModuleDialog) -> int:
        shown.append(dialog)
        select(dialog, "mpu6050")
        assert dialog.add_button.isEnabled()
        assert dialog.scl_combo is not None and dialog.sda_combo is not None
        assert dialog.scl_combo.currentText() == "PB6 · I2C1"
        assert "src/mpu6050.rs" in dialog.changes.text()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    env.window.add_module_requested.emit()
    assert shown and env.saved == 1  # open files are saved before main.rs is edited
    assert (env.folder / "src/mpu6050.rs").is_file()
    assert "mpu.read()" in (env.folder / "src/main.rs").read_text()
    assert env.opened == [env.folder / "src/main.rs"]
    (toast,) = env.window.toasts.toasts
    assert toast.title_text == "MPU-6050 додано" and "SCL → PB6" in toast.body_text

    # A second time the dialog says why it cannot, and "Add" is off.
    def refused(dialog: ModuleDialog) -> int:
        select(dialog, "mpu6050")
        assert not dialog.add_button.isEnabled() and dialog.problem.isVisibleTo(dialog)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ModuleDialog, "exec", refused)
    assert not env.controller.open()


def select(dialog: ModuleDialog, module_id: str) -> None:
    from PySide6.QtCore import Qt

    for row in range(dialog.list.count()):
        if dialog.list.item(row).data(Qt.ItemDataRole.UserRole) == module_id:
            dialog.list.setCurrentRow(row)


def test_choosing_other_pins(qtbot, dispose, tmp_path: Path, monkeypatch) -> None:
    env = Env(qtbot, dispose, tmp_path)

    def answer(dialog: ModuleDialog) -> int:
        select(dialog, "bmp180")
        scl = dialog.scl_combo
        assert scl is not None
        assert [scl.itemText(i) for i in range(scl.count())] == ["PB6 · I2C1", "PB8 · I2C1"]
        scl.setCurrentIndex(1)
        scl.activated.emit(1)
        # On the F103 SDA follows SCL (remap): only PB9 goes with PB8.
        sda = dialog.sda_combo
        assert sda is not None and [sda.itemText(i) for i in range(sda.count())] == ["PB9 · I2C1"]
        assert dialog.add_button.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    assert env.controller.open()
    main = (env.folder / "src/main.rs").read_text()
    assert "p.I2C1, p.PB8, p.PB9" in main and "Bmp180::new" in main


def test_a_second_module_offers_the_bus_already_there(
    qtbot, dispose, tmp_path: Path, monkeypatch
) -> None:
    env = Env(qtbot, dispose, tmp_path)
    assert env.controller.add("mpu6050", I2cPinChoice("I2C1", "PB8", "PB9"))

    def answer(dialog: ModuleDialog) -> int:
        select(dialog, "bmp180")
        assert dialog.pins == I2cPinChoice("I2C1", "PB8", "PB9")
        assert dialog.add_button.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    assert env.controller.open()
    main = (env.folder / "src/main.rs").read_text()
    assert main.count("I2c::new_blocking(") == 1 and "Bmp180::new" in main


def test_code_without_a_place_is_offered_to_copy(qtbot, dispose, tmp_path: Path) -> None:
    from PySide6.QtGui import QGuiApplication

    env = Env(qtbot, dispose, tmp_path, template="blank")
    assert env.controller.add("mpu6050")
    (toast,) = env.window.toasts.toasts
    assert toast.action_button is not None
    toast.action_button.click()
    assert "Mpu6050::new" in QGuiApplication.clipboard().text()


def test_nothing_happens_while_building(qtbot, dispose, tmp_path: Path) -> None:
    env = Env(qtbot, dispose, tmp_path)
    env.busy = True
    assert not env.controller.open()
    assert not (env.folder / "src/mpu6050.rs").exists()


def test_choosing_the_pins_of_a_display(qtbot, dispose, tmp_path: Path, monkeypatch) -> None:
    env = Env(qtbot, dispose, tmp_path)

    def answer(dialog: ModuleDialog) -> int:
        select(dialog, "ili9341")
        assert set(dialog.pin_combos) == {"sck", "mosi", "cs", "dc", "rst"}
        sck = dialog.pin_combos["sck"]
        assert [sck.itemText(i) for i in range(sck.count())] == ["PA5 · SPI1", "PB3 · SPI1"]
        # SPI1 remapped: MOSI and MISO follow SCK, CS/DC/RESET stay.
        sck.setCurrentIndex(1)
        sck.activated.emit(1)
        assert dialog.pins == SpiPinChoice("SPI1", "PB3", "PB5", "PA4", "PB0", "PB1", "PB4")
        cs = dialog.pin_combos["cs"]
        assert cs.currentText() == "PA4"
        cs.setCurrentIndex(cs.findText("PA15"))
        cs.activated.emit(cs.currentIndex())
        assert dialog.pins == SpiPinChoice("SPI1", "PB3", "PB5", "PA15", "PB0", "PB1", "PB4")
        # The LED of the example is taken: the dialog says so and "Add" is off.
        dc = dialog.pin_combos["dc"]
        dc.setCurrentIndex(dc.findText("PC13"))
        dc.activated.emit(dc.currentIndex())
        assert not dialog.add_button.isEnabled() and "PC13" in dialog.problem.text()
        dc = dialog.pin_combos["dc"]  # the rows are made anew
        dc.setCurrentIndex(dc.findText("PB10"))
        dc.activated.emit(dc.currentIndex())
        assert dialog.add_button.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    assert env.controller.open()
    main = (env.folder / "src/main.rs").read_text()
    assert "new_blocking_txonly(p.SPI1, p.PB3, p.PB5, config)" in main
    assert "Output::new(p.PA15," in main and "Output::new(p.PB10," in main


def test_rfid_miso_follows_the_bus(qtbot, dispose, tmp_path: Path, monkeypatch) -> None:
    """MISO is shown, not chosen: it is the one of the chosen SCK/MOSI."""
    env = Env(qtbot, dispose, tmp_path)

    def miso_shown(dialog: ModuleDialog) -> str:
        labels = [w.text() for w in dialog._wiring_cells if isinstance(w, QLabel)]
        return labels[labels.index("MISO") + 2]

    def answer(dialog: ModuleDialog) -> int:
        select(dialog, "rc522")
        assert set(dialog.pin_combos) == {"sck", "mosi", "cs", "rst"}
        assert miso_shown(dialog) == "PA6"
        sck = dialog.pin_combos["sck"]
        sck.setCurrentIndex(1)  # SPI1 remapped to PB3/PB5
        sck.activated.emit(1)
        assert dialog.pins is not None and dialog.pins.miso_pin == "PB4"
        assert miso_shown(dialog) == "PB4"
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    assert env.controller.open()
    main = (env.folder / "src/main.rs").read_text()
    assert "Spi::new_blocking(p.SPI1, p.PB3, p.PB5, p.PB4, config)" in main


def test_choosing_the_pins_of_the_clock(qtbot, dispose, tmp_path: Path, monkeypatch) -> None:
    """A module on plain GPIO: each of its pins comes from the GPIO list."""
    env = Env(qtbot, dispose, tmp_path)

    def answer(dialog: ModuleDialog) -> int:
        select(dialog, "ds1302")
        assert set(dialog.pin_combos) == {"clk", "dat", "rst"}
        dat = dialog.pin_combos["dat"]
        offered = [dat.itemText(i) for i in range(dat.count())]
        assert dat.currentText() == "PA2" and "PB12" in offered and "PA13" not in offered
        dat.setCurrentIndex(dat.findText("PB12"))
        dat.activated.emit(dat.currentIndex())
        assert dialog.pins == GpioPinChoice((("clk", "PA1"), ("dat", "PB12"), ("rst", "PA3")))
        assert dialog.add_button.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    assert env.controller.open()
    assert "Flex::new(p.PB12)" in (env.folder / "src/main.rs").read_text()


def test_the_display_cannot_take_the_swd_pins(qtbot, dispose, tmp_path: Path, monkeypatch) -> None:
    env = Env(qtbot, dispose, tmp_path)

    def answer(dialog: ModuleDialog) -> int:
        select(dialog, "ili9341")
        cs = dialog.pin_combos["cs"]
        offered = [cs.itemText(i) for i in range(cs.count())]
        assert "PA4" in offered and "PA13" not in offered and "PA14" not in offered
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    assert not env.controller.open()


def test_the_display_says_where_to_look(qtbot, dispose, tmp_path: Path) -> None:
    env = Env(qtbot, dispose, tmp_path)
    assert env.controller.add("ili9341")
    (toast,) = env.window.toasts.toasts
    assert "на екрані модуля" in toast.body_text and "RTT" not in toast.body_text


def test_the_led_strip_needs_mosi_alone(qtbot, dispose, tmp_path: Path, monkeypatch) -> None:
    """A WS2812 strip is wired to MOSI only: every MOSI pin is offered, the SCK one moves along."""
    env = Env(qtbot, dispose, tmp_path)

    def answer(dialog: ModuleDialog) -> int:
        select(dialog, "ws2812")
        assert set(dialog.pin_combos) == {"mosi"}
        mosi = dialog.pin_combos["mosi"]
        assert [mosi.itemText(i) for i in range(mosi.count())] == ["PA7 · SPI1", "PB5 · SPI1"]
        mosi.setCurrentIndex(1)
        mosi.activated.emit(1)
        assert (dialog.pins.peripheral, dialog.pins.sck_pin, dialog.pins.mosi_pin) == (
            "SPI1",
            "PB3",
            "PB5",
        )
        assert dialog.add_button.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ModuleDialog, "exec", answer)
    assert env.controller.open()
    main = (env.folder / "src/main.rs").read_text()
    assert "new_blocking_txonly_nosck(p.SPI1, p.PB5, config)" in main and "p.PB3" not in main
    (toast,) = env.window.toasts.toasts
    assert "світлодіоди" in toast.body_text


def test_an_oled_on_i2c_says_where_to_look(qtbot, dispose, tmp_path: Path) -> None:
    env = Env(qtbot, dispose, tmp_path)
    assert env.controller.add("ssd1306")
    (toast,) = env.window.toasts.toasts
    assert "на екрані модуля" in toast.body_text and "RTT" not in toast.body_text
