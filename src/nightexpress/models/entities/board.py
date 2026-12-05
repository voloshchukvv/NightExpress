"""Development board definitions."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from nightexpress.i18n import FALLBACK_LANGUAGE, localized
from nightexpress.models.entities.gpio import require_pin

_BOARD_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class UploadMethod(Enum):
    PROBE_RS = "probe-rs"
    SERIAL_BOOTLOADER = "serial-bootloader"
    USB_DFU = "usb-dfu"  # the ROM bootloader over the chip's own USB (STM32F4: dfu-util)


class SupportStatus(Enum):
    VERIFIED = "verified"  # checked on real hardware
    EXPERIMENTAL = "experimental"


@dataclass(frozen=True)
class LedInfo:
    pin: str
    active_low: bool

    def __post_init__(self) -> None:
        require_pin(self.pin, "led")


@dataclass(frozen=True)
class ButtonInfo:
    pin: str
    active_low: bool  # pressed = LOW: the button goes to GND, the pin is pulled up
    on_board: bool  # False: the board has no user button, the user wires one to ``pin``

    def __post_init__(self) -> None:
        require_pin(self.pin, "button")


@dataclass(frozen=True)
class UartInfo:
    peripheral: str  # e.g. "USART1"
    tx_pin: str
    rx_pin: str

    def __post_init__(self) -> None:
        require_pin(self.tx_pin, "uart.tx")
        require_pin(self.rx_pin, "uart.rx")


@dataclass(frozen=True)
class I2cInfo:
    """The I2C bus that modules (sensors, displays) are wired to on this board."""

    peripheral: str  # e.g. "I2C1"
    scl_pin: str
    sda_pin: str

    def __post_init__(self) -> None:
        require_pin(self.scl_pin, "i2c.scl")
        require_pin(self.sda_pin, "i2c.sda")


@dataclass(frozen=True)
class SpiInfo:
    """The SPI bus that modules (displays) are wired to on this board, with the usual pins for
    the control lines such a module needs besides the bus: chip select, data/command, reset."""

    peripheral: str  # e.g. "SPI1"
    sck_pin: str
    mosi_pin: str
    cs_pin: str
    dc_pin: str
    rst_pin: str

    def __post_init__(self) -> None:
        pins = (self.sck_pin, self.mosi_pin, self.cs_pin, self.dc_pin, self.rst_pin)
        for pin, role in zip(pins, ("sck", "mosi", "cs", "dc", "rst"), strict=True):
            require_pin(pin, f"spi.{role}")
        if len(set(pins)) != len(pins):
            raise ValueError(f"spi: a pin is used twice in {pins}")


class FeatureKind(Enum):
    """What a board has besides the chip, shown when the board is chosen."""

    SPI_FLASH = "spi_flash"  # value: size, e.g. "8 MB"
    QSPI_FLASH = "qspi_flash"  # value: size
    EXTERNAL_FLASH = "external_flash"  # value: size (the program may run from it: H7R/S)
    SDRAM = "sdram"  # value: size, or empty when not known
    DISPLAY = "display"  # value: what it is, e.g. '0.96" ST7735 TFT'
    MICROSD = "microsd"
    USB = "usb"  # value: the connector(s), e.g. "USB-C"
    CRYSTAL = "crystal"  # value: frequency in MHz, e.g. "8"
    STLINK = "stlink"  # a debug probe on the board (Nucleo)
    RADIO = "radio"  # value: e.g. "Bluetooth LE 5"
    RTC_BATTERY = "rtc_battery"
    LCD_CONNECTOR = "lcd_connector"


@dataclass(frozen=True)
class BoardFeature:
    kind: FeatureKind
    value: str = ""


@dataclass(frozen=True)
class UploadMethodSupport:
    method: UploadMethod
    status: SupportStatus


@dataclass(frozen=True)
class BoardDefinition:
    id: str  # kebab-case, e.g. "stm32f103c6-minimal"
    display_names: Mapping[str, str]  # {language: name}, see localized_texts
    chip_id: str
    aliases: tuple[str, ...]  # part markings (STM32F103C6T6A), shown and searched
    led: LedInfo | None
    button: ButtonInfo | None
    uart: UartInfo | None
    upload_methods: tuple[UploadMethodSupport, ...]
    default_upload_method: UploadMethod
    status: SupportStatus
    notes: str = ""
    i2c: I2cInfo | None = None  # the bus for modules; None: no I2C described
    spi: SpiInfo | None = None  # the bus for displays; None: no SPI described
    # What people call the board ("Blue Pill", "Nucleo-F401RE"), all of them searched. The
    # first one is shown in brackets after the name: "STM32F103C6 (Blue Pill)".
    nicknames: tuple[str, ...] = ()
    features: tuple[BoardFeature, ...] = ()  # what is on the board besides the chip

    @property
    def display_name(self) -> str:
        """The name in the current interface language, with the usual nickname."""
        return self._with_nickname(localized(self.display_names))

    @property
    def display_name_en(self) -> str | None:
        """The English name for generated projects, whose files are always in English."""
        name = self.display_names.get(FALLBACK_LANGUAGE)
        return self._with_nickname(name) if name else None

    def _with_nickname(self, name: str) -> str:
        return f"{name} ({self.nicknames[0]})" if self.nicknames else name

    def __post_init__(self) -> None:
        if not _BOARD_ID_RE.match(self.id):
            raise ValueError(f"board id {self.id!r} must be kebab-case")
        if not self.display_name.strip():
            raise ValueError(f"{self.id}: display_name is empty")
        if not self.upload_methods:
            raise ValueError(f"{self.id}: at least one upload method is required")
        methods = [m.method for m in self.upload_methods]
        if len(set(methods)) != len(methods):
            raise ValueError(f"{self.id}: duplicate upload methods")
        if self.default_upload_method not in methods:
            raise ValueError(f"{self.id}: default upload method is not in upload_methods")

    def supports(self, method: UploadMethod) -> bool:
        return any(m.method is method for m in self.upload_methods)

    def method_status(self, method: UploadMethod) -> SupportStatus | None:
        for m in self.upload_methods:
            if m.method is method:
                return m.status
        return None
