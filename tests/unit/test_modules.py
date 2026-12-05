"""Add module: what adding a module changes in a project made from each template."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from nightexpress.models.entities import GpioPinChoice, I2cPinChoice, SpiPinChoice
from nightexpress.services.board_catalog import BoardCatalog
from nightexpress.services.modules import (
    ModuleError,
    apply,
    default_pins,
    existing_i2c_buses,
    free_gpio,
    load_modules,
    plan_install,
    wiring_for,
)
from nightexpress.services.pin_catalog import load_chip_pins
from nightexpress.services.project_generator import ProjectGenerator, make_context

CATALOG = BoardCatalog.load()
MODULES = {p.id: p for p in load_modules()}
MPU, BMP = MODULES["mpu6050"], MODULES["bmp180"]
TFT = MODULES["ili9341"]
RFID = MODULES["rc522"]
CLOCK = MODULES["ds1302"]
SONAR = MODULES["hcsr04"]
CHIP_PINS = load_chip_pins()


def project(tmp_path: Path, template: str, board_id: str = "stm32f103c6-minimal") -> Path:
    board = CATALOG.get_board(board_id)
    folder = tmp_path / template
    ProjectGenerator().generate(
        template, folder, make_context(template, board, CATALOG.chip_for(board))
    )
    return folder


def added(folder: Path, board_id: str = "stm32f103c6-minimal", definition=MPU, pins=None) -> str:
    plan = plan_install(folder, definition, CATALOG.get_board(board_id), pins=pins)
    apply(folder, plan)
    return (folder / "src/main.rs").read_text()


def test_the_mpu6050_joins_a_blink_project(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    plan = plan_install(folder, MPU, CATALOG.get_board("stm32f103c6-minimal"))
    assert plan.wiring == (("VCC", "3.3V"), ("GND", "GND"), ("SCL", "PB6"), ("SDA", "PB7"))
    assert {str(c.path): c.created for c in plan.changes} == {
        "src/mpu6050.rs": True,
        "src/main.rs": False,
        "Cargo.toml": False,
        ".cargo/config.toml": False,
    }
    assert plan.manual == ""
    assert not (folder / "src/mpu6050.rs").exists()  # planning writes nothing

    main = added(folder)
    assert "mod mpu6050;" in main and "use defmt_rtt as _;" in main
    init = main.index("p.I2C1, p.PB6, p.PB7, Default::default(),")
    assert (
        main.index("embassy_stm32::init(") < init < main.index("loop {") < main.index("mpu.read()")
    )
    assert "Mpu6050::new(embedded_hal_bus::i2c::RefCellDevice::new(&i2c1))" in main
    cargo = (folder / "Cargo.toml").read_text()
    assert 'embedded-hal = "1.0"' in cargo and 'defmt-rtt = "1.0"' in cargo
    assert 'embedded-hal-bus = "0.3"' in cargo
    assert 'panic-halt = "1.0.0"' in cargo  # the rest stays as it was
    config = (folder / ".cargo/config.toml").read_text()
    assert "link-arg=-Tdefmt.x" in config and 'DEFMT_LOG = "info"' in config
    assert (folder / "src/mpu6050.rs").read_text() == MPU.driver


def test_a_multiline_init_call_is_not_split(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    path = folder / "src/main.rs"
    call = "let p = embassy_stm32::init(Default::default());"
    multiline = (
        "let p = embassy_stm32::init({\n"
        '        let config = embassy_stm32::Config::default(); // a "(" in a comment\n'
        r"""        let _: (char, char, char, &'static str) = ('(', '\'', '\u{28}', "(\"");"""
        "\n"
        "        config\n"
        "    });"
    )
    path.write_text(path.read_text().replace(call, multiline))
    main = added(folder)
    assert multiline in main
    assert main.index("    });") < main.index("p.I2C1, p.PB6, p.PB7") < main.index("loop {")


def test_a_nucleo_uses_its_arduino_header_pins(tmp_path: Path) -> None:
    main = added(project(tmp_path, "button", "nucleo-f103rb"), "nucleo-f103rb")
    assert "p.I2C1, p.PB8, p.PB9, Default::default()," in main


def test_a_defmt_project_keeps_its_settings(tmp_path: Path) -> None:
    folder = project(tmp_path, "rtt_hello")
    plan = plan_install(folder, MPU, CATALOG.get_board("stm32f103c6-minimal"))
    assert ".cargo/config.toml" not in {str(c.path) for c in plan.changes}
    main = added(folder)
    assert main.count("defmt_rtt") == 1  # the program already sends to RTT


def test_without_a_place_for_it_the_code_is_left_to_paste(tmp_path: Path) -> None:
    folder = project(tmp_path, "blank")
    plan = plan_install(folder, MPU, CATALOG.get_board("stm32f103c6-minimal"))
    assert "Mpu6050::new" in plan.manual and "mpu.read()" in plan.manual
    apply(folder, plan)
    assert "mod mpu6050;" in (folder / "src/main.rs").read_text()


def test_it_is_added_once(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    added(folder)
    with pytest.raises(ModuleError, match="MPU-6050"):
        plan_install(folder, MPU, CATALOG.get_board("stm32f103c6-minimal"))


def test_pins_already_in_use_are_refused(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    main = folder / "src/main.rs"
    main.write_text(main.read_text().replace("p.PC13", "p.PB6"))
    with pytest.raises(ModuleError, match="PB6"):
        plan_install(folder, MPU, CATALOG.get_board("stm32f103c6-minimal"))


def test_a_board_without_i2c_is_refused(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    board = dataclasses.replace(CATALOG.get_board("stm32f103c6-minimal"), i2c=None)
    with pytest.raises(ModuleError, match="I2C"):
        plan_install(folder, MPU, board)


def test_every_board_of_the_catalog_has_an_i2c_bus() -> None:
    assert all(board.i2c is not None for board in CATALOG.boards)


def test_modules_on_one_bus_share_it(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    added(folder)
    plan = plan_install(folder, BMP, CATALOG.get_board("stm32f103c6-minimal"))
    assert plan.shares_bus
    assert {str(c.path) for c in plan.changes} == {"src/bmp180.rs", "src/main.rs"}
    apply(folder, plan)
    main = (folder / "src/main.rs").read_text()
    assert main.count("I2c::new_blocking(") == 1
    assert main.count("RefCellDevice::new(&i2c1)") == 2
    bus = main.index("let i2c1 =")
    assert bus < main.index("Bmp180::new") < main.index("loop {") < main.index("bmp.read()")
    assert main.index("mod mpu6050;") < main.index("mod bmp180;") < main.index("use defmt_rtt")
    assert existing_i2c_buses(main) == [I2cPinChoice("I2C1", "PB6", "PB7")]


def test_the_same_bus_on_other_pins_is_refused(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    added(folder)
    with pytest.raises(ModuleError, match="PB6/PB7"):
        plan_install(
            folder,
            BMP,
            CATALOG.get_board("stm32f103c6-minimal"),
            pins=I2cPinChoice("I2C1", "PB8", "PB9"),
        )


def test_chosen_pins_and_a_second_bus(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    main = added(folder, "stm32f103c8-bluepill", pins=I2cPinChoice("I2C1", "PB8", "PB9"))
    assert "p.I2C1, p.PB8, p.PB9" in main
    main = added(folder, "stm32f103c8-bluepill", BMP, I2cPinChoice("I2C2", "PB10", "PB11"))
    assert "let i2c2 =" in main and "p.I2C2, p.PB10, p.PB11" in main
    assert "Bmp180::new(embedded_hal_bus::i2c::RefCellDevice::new(&i2c2))" in main


def test_wiring_rows_mark_the_pins_to_choose() -> None:
    assert wiring_for(BMP, I2cPinChoice("I2C1", "PB8", "PB9")) == (
        ("VCC", "3.3V", None),
        ("GND", "GND", None),
        ("SCL", "PB8", "scl"),
        ("SDA", "PB9", "sda"),
    )


def test_pin_data_covers_the_catalog() -> None:
    """Every chip has embassy's pin data, and each board's usual bus is one it allows."""
    assert {chip.id for chip in CATALOG.chips} <= set(CHIP_PINS)
    for board in CATALOG.boards:
        pins = CHIP_PINS[CATALOG.chip_for(board).id]
        assert default_pins(board, MPU) in pins.i2c_choices(), board.id
        spi = default_pins(board, TFT)
        assert isinstance(spi, SpiPinChoice)
        assert any(
            bus.peripheral == spi.peripheral and (spi.sck_pin, spi.mosi_pin) in bus.pin_pairs()
            for bus in pins.spi
        ), board.id
        assert {spi.cs_pin, spi.dc_pin, spi.rst_pin} <= set(pins.gpio), board.id
        # MISO (the RC522) is the one of the board's bus, and never the LED of blink.
        miso = default_pins(board, RFID, pins)
        assert isinstance(miso, SpiPinChoice)
        bus = next(b for b in pins.spi if b.peripheral == spi.peripheral)
        assert miso.miso_pin in bus.miso, board.id
        assert board.led is None or board.led.pin != miso.miso_pin, board.id
        if board.led is not None:  # the blink example keeps its LED
            assert board.led.pin not in spi.pins, board.id
    # STM32F1: SCL and SDA move together, so PB6 with PB9 is not offered.
    f103 = CHIP_PINS["STM32F103C6"].i2c_choices()
    assert I2cPinChoice("I2C1", "PB6", "PB9") not in f103
    assert I2cPinChoice("I2C1", "PB8", "PB9") in f103


def test_every_driver_is_tested_on_the_computer() -> None:
    """scripts/check.sh runs `cargo test` in tests/drivers: each driver must be listed there."""
    lib = (Path(__file__).resolve().parents[1] / "drivers" / "src" / "lib.rs").read_text()
    for definition in MODULES.values():
        assert f"modules/{definition.id}/{definition.module}.rs" in lib, definition.id


# --- a module on SPI: the ILI9341 display ----------------------------------------------------


def test_the_display_joins_a_blink_project(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    plan = plan_install(folder, TFT, CATALOG.get_board("stm32f103c6-minimal"))
    assert dict(plan.wiring) == {
        "VCC": "3.3V",
        "GND": "GND",
        "CS": "PA4",
        "RESET": "PB1",
        "DC": "PB0",
        "SDI (MOSI)": "PA7",
        "SCK": "PA5",
        "LED": "3.3V",
    }
    assert not plan.shares_bus and plan.manual == ""
    main = added(folder, definition=TFT)
    assert "mod ili9341;" in main
    setup = main.index("Spi::new_blocking_txonly(p.SPI1, p.PA5, p.PA7, config)")
    assert main.index("embassy_stm32::init(") < setup < main.index("loop {")
    # Asked for 20 MHz straight away, embassy would stop on a bus clock below it (8 MHz here).
    assert "Hertz(20_000_000)" not in main and ".min(20_000_000)" in main
    assert "Output::new(p.PA4, Level::High" in main and "Output::new(p.PB0," in main
    assert "Output::new(p.PB1," in main and "clocks(&p.RCC)" in main
    assert main.index("loop {") < main.index("ili9341.draw_number(")
    assert "\n\n\n" not in main
    cargo = (folder / "Cargo.toml").read_text()
    assert 'embedded-hal = "1.0"' in cargo and "embedded-hal-bus" not in cargo  # I2C only
    assert (folder / "src/ili9341.rs").read_text() == TFT.driver


def test_a_nucleo_puts_the_display_on_spi2(tmp_path: Path) -> None:
    """PA5 (SPI1 SCK) is the LED of a Nucleo, so the display goes to the morpho header."""
    main = added(project(tmp_path, "blink", "nucleo-f411re"), "nucleo-f411re", TFT)
    assert "new_blocking_txonly(p.SPI2, p.PB13, p.PB15, config)" in main
    assert "p.PA5" in main  # the LED of the example


def test_display_with_sensors(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    added(folder, "stm32f103c8-bluepill", BMP)
    main = added(folder, "stm32f103c8-bluepill", TFT)
    assert "Bmp180::new" in main and "Ili9341::new" in main
    assert main.count("use defmt_rtt as _;") == 1


def test_display_pins_already_in_use_are_refused(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    board = CATALOG.get_board("stm32f103c6-minimal")
    pins = dataclasses.replace(default_pins(board, TFT), dc_pin="PC13")  # the LED
    with pytest.raises(ModuleError, match="PC13"):
        plan_install(folder, TFT, board, pins=pins)


def test_a_pin_cannot_do_two_jobs(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    board = CATALOG.get_board("stm32f103c6-minimal")
    pins = dataclasses.replace(default_pins(board, TFT), rst_pin="PA4")  # CS
    with pytest.raises(ModuleError, match="PA4"):
        plan_install(folder, TFT, board, pins=pins)


def test_a_board_without_spi_is_refused(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink")
    board = dataclasses.replace(CATALOG.get_board("stm32f103c6-minimal"), spi=None)
    with pytest.raises(ModuleError, match="SPI"):
        plan_install(folder, TFT, board)


def test_display_wiring_rows_mark_every_pin_to_choose() -> None:
    pins = SpiPinChoice("SPI1", "PB3", "PB5", "PA15", "PB0", "PB1")
    roles = {module: role for module, _pin, role in wiring_for(TFT, pins)}
    assert roles == {
        "VCC": None,
        "GND": None,
        "CS": "cs",
        "RESET": "rst",
        "DC": "dc",
        "SDI (MOSI)": "mosi",
        "SCK": "sck",
        "LED": None,
    }


# --- the PCD8544 (Nokia 5110) display -----------------------------------------------------------


def test_the_nokia_display_joins_a_blink_project(tmp_path: Path) -> None:
    lcd = MODULES["pcd8544"]
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    plan = plan_install(folder, lcd, CATALOG.get_board("stm32f103c8-bluepill"))
    assert [row[0] for row in plan.wiring] == [
        "RST", "CE", "DC", "DIN", "CLK", "VCC", "LIGHT", "GND"
    ]  # fmt: skip
    assert dict(plan.wiring)["LIGHT"] == "GND"
    main = added(folder, "stm32f103c8-bluepill", lcd)
    assert "mod pcd8544;" in main and "Pcd8544::new(" in main
    assert "Hertz(4_000_000)" in main
    assert main.index("loop {") < main.index("pcd8544.draw_number(") < main.rindex("flush()")
    # Both on SPI1: the second display is refused; on SPI2 it can join.
    with pytest.raises(ModuleError, match="SPI1"):
        added(folder, "stm32f103c8-bluepill", TFT)
    main = added(folder, "stm32f103c8-bluepill", TFT, SPI2)
    assert "Ili9341::new(" in main and "Pcd8544::new(" in main


def test_modules_added_before_the_rename_are_found(tmp_path: Path) -> None:
    """Projects from older versions mark their `mod` lines with "Add peripheral"."""
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    main_rs = folder / "src/main.rs"
    added(folder, "stm32f103c8-bluepill", BMP)
    main_rs.write_text(main_rs.read_text().replace('"Add module"', '"Add peripheral"'))
    main = added(folder, "stm32f103c8-bluepill", MPU)
    lines = main.splitlines()
    assert lines.index(next(x for x in lines if x.startswith("mod mpu6050;"))) == 1 + lines.index(
        next(x for x in lines if x.startswith("mod bmp180;"))
    )


def test_a_workspace_member_uses_the_cargo_config_of_the_workspace(tmp_path: Path) -> None:
    """Cargo looks for .cargo/config.toml above the member too; workspaces keep it at the root."""
    member = project(tmp_path / "ws", "blink")
    workspace = member.parent
    (workspace / ".cargo").mkdir()
    (member / ".cargo/config.toml").rename(workspace / ".cargo/config.toml")
    (member / ".cargo").rmdir()
    board = CATALOG.get_board("stm32f103c6-minimal")
    with pytest.raises(ModuleError, match=r"config\.toml"):
        plan_install(member, MPU, board)  # on its own the member has none
    plan = plan_install(member, MPU, board, workspace_root=workspace)
    assert "../.cargo/config.toml" in [str(change.path) for change in plan.changes]
    apply(member, plan)
    assert "defmt" in (workspace / ".cargo/config.toml").read_text()
    assert not (member / ".cargo").exists()


# --- every module ------------------------------------------------------------------------------

LANGUAGES = {"uk", "en", "es", "fr", "de", "pt_BR", "pl", "zh_CN"}
# Second buses and free pins of a Blue Pill, for the SPI modules that join after the first.
SPI2 = SpiPinChoice("SPI2", "PB13", "PB15", "PB12", "PA8", "PA9")


@pytest.mark.parametrize("module_id", sorted(MODULES))
def test_every_module_joins_a_blink_project(tmp_path: Path, module_id: str) -> None:
    definition = MODULES[module_id]
    assert set(definition.descriptions) == LANGUAGES, module_id
    assert definition.kind in {"sensor", "display", "light"}
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    plan = plan_install(folder, definition, CATALOG.get_board("stm32f103c8-bluepill"))
    assert plan.manual == ""
    apply(folder, plan)
    main = (folder / "src/main.rs").read_text()
    assert f"mod {definition.module};" in main
    assert "{{" not in main and "{%" not in main
    cargo = (folder / "Cargo.toml").read_text()
    assert ("embedded-hal-bus" in cargo) == (definition.bus == "i2c")


def test_the_modules_name_their_variables_apart() -> None:
    """Any modules can share a project: what one declares, no other does (but the delay)."""
    declared: dict[str, str] = {}
    for definition in MODULES.values():
        for name in re.findall(r"^let (?:mut )?(\w+)", definition.init, re.MULTILINE):
            if name == "cycles_per_ms":  # the same value wherever it is worked out
                continue
            assert name not in declared, f"{name}: {declared.get(name)} and {definition.id}"
            declared[name] = definition.id


def test_all_the_modules_in_one_project(tmp_path: Path) -> None:
    """The I2C ones share I2C1, two SPI ones take SPI1 and SPI2."""
    board_id = "stm32f103c8-bluepill"
    folder = project(tmp_path, "blink", board_id)
    for definition in MODULES.values():
        if definition.bus == "i2c":
            added(folder, board_id, definition)
    added(folder, board_id, MODULES["st7789"])
    main = added(folder, board_id, MODULES["max7219"], SPI2)
    assert main.count("I2c::new_blocking(") == 1
    assert main.count("RefCellDevice::new(&i2c1)") == sum(m.bus == "i2c" for m in MODULES.values())
    assert main.count("use defmt_rtt as _;") == 1


def test_the_led_strip_takes_only_mosi(tmp_path: Path) -> None:
    leds = MODULES["ws2812"]
    assert leds.roles == {"mosi"} and leds.kind == "light"
    assert MODULES["max7219"].roles == {"sck", "mosi", "cs"}
    assert TFT.roles == {"sck", "mosi", "cs", "dc", "rst"}
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    main_rs = folder / "src/main.rs"
    # SCK, CS, DC and RESET of the usual SPI pins are used by the program: no matter.
    text = main_rs.read_text().replace(
        "loop {", "let _x = (p.PA5, p.PA4, p.PB0, p.PB1);\n\n    loop {", 1
    )
    main_rs.write_text(text)
    plan = plan_install(folder, leds, CATALOG.get_board("stm32f103c8-bluepill"))
    assert dict(plan.wiring) == {"5V": "5V", "GND": "GND", "DIN": "PA7"}
    apply(folder, plan)
    main = main_rs.read_text()
    assert "new_blocking_txonly_nosck(p.SPI1, p.PA7, config)" in main
    assert "Ws2812::<_, 8>::new(spi, hz)" in main
    # MOSI itself must be free.
    folder = project(tmp_path / "taken", "blink", "stm32f103c8-bluepill")
    main_rs = folder / "src/main.rs"
    main_rs.write_text(main_rs.read_text().replace("p.PC13", "p.PA7"))
    with pytest.raises(ModuleError, match="PA7"):
        plan_install(folder, leds, CATALOG.get_board("stm32f103c8-bluepill"))


def test_displays_on_i2c_are_displays() -> None:
    assert MODULES["ssd1306"].kind == "display" and MODULES["lcd1602"].kind == "display"
    assert MODULES["bmp280"].kind == "sensor" and MODULES["pcd8544"].kind == "display"


# --- MISO: the RC522 ---------------------------------------------------------------------------


def test_miso_goes_with_the_chosen_sck_and_mosi() -> None:
    f103 = next(bus for bus in CHIP_PINS["STM32F103C6"].spi if bus.peripheral == "SPI1")
    assert f103.miso_for("PA5", "PA7") == "PA6"
    assert f103.miso_for("PB3", "PB5") == "PB4"  # remapped: the MISO of the remap
    f401 = {bus.peripheral: bus for bus in CHIP_PINS["STM32F401CC"].spi}
    assert f401["SPI1"].miso_for("PA5", "PA7") == "PA6"  # between them
    assert f401["SPI1"].miso_for("PB3", "PB5") == "PB4"  # the nearest on the port
    assert f401["SPI2"].miso_for("PB13", "PB15") == "PB14"
    assert dataclasses.replace(f401["SPI2"], miso=()).miso_for("PB13", "PB15") == ""


def test_the_rfid_reader_joins_a_blink_project(tmp_path: Path) -> None:
    assert RFID.roles == {"sck", "mosi", "miso", "cs", "rst"} and RFID.kind == "sensor"
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    plan = plan_install(folder, RFID, CATALOG.get_board("stm32f103c8-bluepill"))
    assert dict(plan.wiring) == {
        "SDA (SS)": "PA4",
        "SCK": "PA5",
        "MOSI": "PA7",
        "MISO": "PA6",
        "GND": "GND",
        "RST": "PB1",
        "3.3V": "3.3V",
    }
    apply(folder, plan)
    main = (folder / "src/main.rs").read_text()
    assert "Spi::new_blocking(p.SPI1, p.PA5, p.PA7, p.PA6, config)" in main
    assert "rfid.read_card()" in main and "mod rc522;" in main


def test_the_rfid_reader_on_a_nucleo_uses_spi2(tmp_path: Path) -> None:
    folder = project(tmp_path, "blink", "nucleo-f401re")
    plan = plan_install(folder, RFID, CATALOG.get_board("nucleo-f401re"))
    assert dict(plan.wiring)["MISO"] == "PB14"


def test_miso_must_be_free_and_must_exist(tmp_path: Path) -> None:
    board = CATALOG.get_board("stm32f103c8-bluepill")
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    main_rs = folder / "src/main.rs"
    main_rs.write_text(main_rs.read_text().replace("p.PC13", "p.PA6"))
    with pytest.raises(ModuleError, match="PA6"):
        plan_install(folder, RFID, board)
    folder = project(tmp_path / "none", "blink", "stm32f103c8-bluepill")
    pins = dataclasses.replace(default_pins(board, RFID, CHIP_PINS["STM32F103C8"]), miso_pin="")
    with pytest.raises(ModuleError, match="MISO"):
        plan_install(folder, RFID, board, pins=pins)


def test_a_display_does_not_take_miso(tmp_path: Path) -> None:
    """MISO is in the pin choice, but only a module wired to it uses it."""
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    main_rs = folder / "src/main.rs"
    main_rs.write_text(main_rs.read_text().replace("p.PC13", "p.PA6"))
    plan_install(folder, TFT, CATALOG.get_board("stm32f103c8-bluepill"))


# --- plain GPIO: the DS1302 --------------------------------------------------------------------


def test_every_board_has_free_pins_for_a_gpio_module() -> None:
    """Three pins that nothing of the board is likely to need: not SWD, the LED, the UART…"""
    assert CLOCK.bus == "gpio" and CLOCK.roles == {"clk", "dat", "rst"}
    for board in CATALOG.boards:
        chip = CHIP_PINS[CATALOG.chip_for(board).id]
        pins = default_pins(board, CLOCK, chip)
        assert isinstance(pins, GpioPinChoice)
        chosen = [pin for _role, pin in pins.pins]
        assert len(set(chosen)) == 3 and set(chosen) <= set(chip.gpio), board.id
        assert not {"PA13", "PA14"} & set(chosen), board.id
        if board.led is not None:
            assert board.led.pin not in chosen, board.id
        if board.uart is not None:
            assert not {board.uart.tx_pin, board.uart.rx_pin} & set(chosen), board.id
        spi = default_pins(board, RFID, chip)
        assert not set(spi.pins) & set(chosen), board.id  # an RC522 can join with its pins


def test_the_clock_joins_a_blink_project(tmp_path: Path) -> None:
    board = CATALOG.get_board("stm32f103c8-bluepill")
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    plan = plan_install(folder, CLOCK, board)
    assert dict(plan.wiring) == {
        "VCC": "3.3V",
        "GND": "GND",
        "CLK": "PA1",
        "DAT": "PA2",
        "RST": "PA3",
    }
    apply(folder, plan)
    main = (folder / "src/main.rs").read_text()
    assert "Flex::new(p.PA2)" in main and "Output::new(p.PA3, Level::Low" in main
    assert "ds1302.read()" in main
    cargo = (folder / "Cargo.toml").read_text()
    assert "embedded-hal-bus" not in cargo


def test_the_default_pins_skip_what_main_uses(tmp_path: Path) -> None:
    board = CATALOG.get_board("stm32f103c8-bluepill")
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    main_rs = folder / "src/main.rs"
    main_rs.write_text(main_rs.read_text().replace("p.PC13", "p.PA1"))
    plan = plan_install(folder, CLOCK, board)
    assert "PA1" not in dict(plan.wiring).values()
    chip = CHIP_PINS["STM32F103C8"]
    assert "PA1" not in free_gpio(board, chip, frozenset({"PA1"}))


def test_gpio_pins_must_be_apart_and_free(tmp_path: Path) -> None:
    board = CATALOG.get_board("stm32f103c8-bluepill")
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    twice = GpioPinChoice((("clk", "PB10"), ("dat", "PB10"), ("rst", "PB11")))
    with pytest.raises(ModuleError, match="окремим"):
        plan_install(folder, CLOCK, board, pins=twice)
    led = GpioPinChoice((("clk", "PB10"), ("dat", "PC13"), ("rst", "PB11")))  # blink's LED
    with pytest.raises(ModuleError, match="PC13"):
        plan_install(folder, CLOCK, board, pins=led)


def test_the_ultrasonic_sensor_takes_two_free_pins(tmp_path: Path) -> None:
    assert SONAR.bus == "gpio" and SONAR.roles == {"trig", "echo"} and SONAR.kind == "sensor"
    board = CATALOG.get_board("stm32f103c8-bluepill")
    folder = project(tmp_path, "blink", "stm32f103c8-bluepill")
    clock = added(folder, "stm32f103c8-bluepill", CLOCK)  # PA1, PA2, PA3
    assert "Flex::new(p.PA2)" in clock
    plan = plan_install(folder, SONAR, board)
    wiring = dict(plan.wiring)
    assert wiring["VCC"] == "5V"
    assert {wiring["TRIG"], wiring["ECHO"]}.isdisjoint({"PA1", "PA2", "PA3"})
    apply(folder, plan)
    main = (folder / "src/main.rs").read_text()
    assert f"Input::new(p.{wiring['ECHO']}, Pull::Down)" in main
    assert "SYST::get_current" in main and "sonar.distance_mm()" in main
