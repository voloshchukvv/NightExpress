"""Microcontroller model definitions."""

from __future__ import annotations

import re
from dataclasses import dataclass

from nightexpress.models.entities.gpio import require_pin

# STM32 part number: "STM32" + 4-char line (F103, G0B1, WB55; 5 chars for WBA65) + pin-count
# letter + flash code, then optional package / temperature / revision suffixes (e.g. T6A in
# STM32F103C6T6A).
_MARKING_RE = re.compile(r"^(STM32[A-Z0-9]{4,5}?[A-Z][A-Z0-9])[A-Z0-9]*$")


def chip_model_from_marking(marking: str) -> str | None:
    """Reduce a full part marking to the model id used in the catalog.

    >>> chip_model_from_marking("stm32f103c6t6a")
    'STM32F103C6'
    """
    cleaned = re.sub(r"[\s\-_]", "", marking).upper()
    match = _MARKING_RE.match(cleaned)
    return match.group(1) if match else None


# The pin-count letter of an STM32 part number (ST's naming scheme).
PIN_COUNTS = {
    "F": 20, "G": 28, "K": 32, "T": 36, "S": 44, "C": 48, "R": 64, "M": 81,
    "O": 90, "V": 100, "Q": 132, "Z": 144, "A": 169, "I": 176, "B": 208, "N": 216,
}  # fmt: skip


@dataclass(frozen=True)
class BootloaderInfo:
    """System-memory (ROM) UART bootloader of the chip."""

    family: str  # stm32loader-style family code, e.g. "F1"
    usart: str  # e.g. "USART1"
    tx_pin: str
    rx_pin: str

    def __post_init__(self) -> None:
        require_pin(self.tx_pin, "bootloader.tx")
        require_pin(self.rx_pin, "bootloader.rx")


@dataclass(frozen=True)
class ChipDefinition:
    id: str  # model id, e.g. "STM32F103C6"
    family: str  # e.g. "STM32F1"
    core: str  # e.g. "cortex-m3"
    target_triple: str  # e.g. "thumbv7m-none-eabi"
    flash_kb: int
    ram_kb: int
    embassy_feature: str  # e.g. "stm32f103c6"
    probe_rs_name: str  # name in `probe-rs chip list`, may differ from the marking
    dev_id: int  # expected DEV_ID from DBGMCU_IDCODE, e.g. 0x412
    idcode_address: int  # DBGMCU_IDCODE register address
    flash_size_address: int  # flash size register (KB, 16-bit)
    default_sysclk_hz: int  # core clock right after embassy_stm32::init(Default::default())
    max_sysclk_hz: int  # the fastest the core may run (datasheet)
    bootloader: BootloaderInfo | None
    # More features of embassy-stm32 the chip needs, e.g. "single-bank" where the flash can be
    # one bank or two and embassy wants the choice made.
    embassy_extra_features: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if chip_model_from_marking(self.id) != self.id:
            raise ValueError(f"chip id {self.id!r} is not a normalized model id")
        if self.flash_kb <= 0 or self.ram_kb <= 0:
            raise ValueError(f"{self.id}: flash_kb and ram_kb must be positive")
        if not self.target_triple.startswith("thumbv"):
            raise ValueError(f"{self.id}: unexpected target triple {self.target_triple!r}")
        if self.default_sysclk_hz <= 0:
            raise ValueError(f"{self.id}: default_sysclk_hz must be positive")
        if self.max_sysclk_hz < self.default_sysclk_hz:
            raise ValueError(f"{self.id}: max_sysclk_hz is below default_sysclk_hz")
        if not 0 < self.dev_id <= 0xFFF:
            raise ValueError(f"{self.id}: dev_id must be a 12-bit value")

    @property
    def package_pins(self) -> int | None:
        """How many pins the package has, from the pin-count letter of the model id (C in
        STM32F103C6: 48); None for a letter not known here."""
        match = _MARKING_RE.match(self.id)
        letter = match.group(1)[-2] if match else ""
        return PIN_COUNTS.get(letter)

    @property
    def flash_bytes(self) -> int:
        return self.flash_kb * 1024

    @property
    def ram_bytes(self) -> int:
        return self.ram_kb * 1024


@dataclass(frozen=True)
class I2cPinChoice:
    """One way to wire an I2C bus: the peripheral and its SCL/SDA pins."""

    peripheral: str  # e.g. "I2C1"
    scl_pin: str
    sda_pin: str


@dataclass(frozen=True)
class I2cBusPins:
    """The pins one I2C peripheral of a chip can use (from embassy's chip data)."""

    peripheral: str
    scl: tuple[str, ...]
    sda: tuple[str, ...]
    # STM32F1: the pins move in pairs (AFIO remap), only these (SCL, SDA) work. Empty: any
    # SCL with any SDA.
    pairs: tuple[tuple[str, str], ...] = ()

    def choices(self) -> list[I2cPinChoice]:
        pairs = self.pairs or tuple((scl, sda) for scl in self.scl for sda in self.sda)
        return [I2cPinChoice(self.peripheral, scl, sda) for scl, sda in pairs]


@dataclass(frozen=True)
class SpiPinChoice:
    """One way to wire a module on SPI: the peripheral, its SCK/MOSI pins, the three GPIO
    outputs for chip select, data/command and reset, and the MISO pin that goes with SCK/MOSI
    (for a module that answers, such as the RC522; "" where the chip data has none)."""

    peripheral: str  # e.g. "SPI1"
    sck_pin: str
    mosi_pin: str
    cs_pin: str
    dc_pin: str
    rst_pin: str
    miso_pin: str = ""

    @property
    def pins(self) -> tuple[str, ...]:
        pins = (self.sck_pin, self.mosi_pin, self.cs_pin, self.dc_pin, self.rst_pin)
        return (*pins, self.miso_pin) if self.miso_pin else pins


@dataclass(frozen=True)
class GpioPinChoice:
    """A module on plain GPIO, driven by its driver bit by bit (a DS1302): each of its roles on
    any free pin. ``pins`` are (role, pin) in the order of the module's wiring."""

    pins: tuple[tuple[str, str], ...]

    def pin(self, role: str) -> str:
        return dict(self.pins)[role]

    def with_pin(self, role: str, pin: str) -> GpioPinChoice:
        return GpioPinChoice(tuple((r, pin if r == role else p) for r, p in self.pins))


@dataclass(frozen=True)
class SpiBusPins:
    """The SCK/MOSI/MISO pins one SPI peripheral of a chip can use (from embassy's chip data)."""

    peripheral: str
    sck: tuple[str, ...]
    mosi: tuple[str, ...]
    # STM32F1: the pins move together (AFIO remap), only these (SCK, MOSI) work. Empty: any
    # SCK with any MOSI.
    pairs: tuple[tuple[str, str], ...] = ()
    miso: tuple[str, ...] = ()
    groups: tuple[tuple[str, ...], ...] = ()  # STM32F1: the pins of each remap

    def pin_pairs(self) -> list[tuple[str, str]]:
        return list(self.pairs or ((sck, mosi) for sck in self.sck for mosi in self.mosi))

    def miso_for(self, sck: str, mosi: str) -> str:
        """The MISO pin to wire with ``sck``/``mosi``; "" if the bus has none.

        STM32F1: the one of their remap. Elsewhere any MISO works; the one next to them is
        taken (PA6 between PA5 and PA7, PB14 between PB13 and PB15), else the nearest on the
        port of SCK, else the first.
        """
        for group in self.groups:
            if sck in group:
                return next((pin for pin in self.miso if pin in group), "")
        if not self.miso:
            return ""

        def distance(pin: str) -> tuple[int, int]:
            if pin[:2] != sck[:2] or not pin[2:].isdigit() or not sck[2:].isdigit():
                return (1, 0)
            number, low = int(pin[2:]), int(sck[2:])
            high = int(mosi[2:]) if mosi[:2] == sck[:2] and mosi[2:].isdigit() else low
            between = min(low, high) <= number <= max(low, high)
            return (0, 0 if between else min(abs(number - low), abs(number - high)))

        return min(self.miso, key=distance)  # min keeps the first of equals


@dataclass(frozen=True)
class ChipPins:
    """What the pins of a chip can do: every GPIO, the analog inputs, the I2C and SPI buses."""

    gpio: tuple[str, ...]
    adc: dict[str, str]  # pin -> analog input, e.g. "PA0" -> "ADC1_IN0"
    i2c: tuple[I2cBusPins, ...]
    spi: tuple[SpiBusPins, ...] = ()

    def i2c_choices(self) -> list[I2cPinChoice]:
        return [choice for bus in self.i2c for choice in bus.choices()]
