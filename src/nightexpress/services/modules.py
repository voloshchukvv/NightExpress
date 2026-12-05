"""Modules a project can be given in one step ("Add module"): sensors, displays…

A module lives in ``resources/modules/<id>/``: ``module.toml`` (name, wiring, the
code to insert) and the driver, a Rust source file copied into the project. Adding one:

- copies the driver to ``src/<module>.rs`` and adds ``mod <module>;`` to ``main.rs``;
- adds what the driver and the inserted code need to ``Cargo.toml`` (embedded-hal, defmt,
  defmt-rtt) and makes defmt work (``.cargo/config.toml``);
- inserts the set-up right after ``embassy_stm32::init`` and a reading at the top of the main
  ``loop``, with the pins chosen in the dialog (the board's usual ones by default). Where
  ``main.rs`` does not look like that, the code is left for the user to paste
  (``InstallPlan.manual``).

Modules on the same I2C bus share it: the first one creates the bus (``let i2c1 =
RefCell::new(I2c::new_blocking(...))``), each module talks through its own
``embedded_hal_bus::i2c::RefCellDevice`` on it, so a GY-87 (MPU-6050 + BMP180) needs two wires.

A module on SPI (a display) creates its bus itself, in its own set-up code: besides SCK and MOSI it
needs GPIO outputs (chip select, data/command, reset), which the dialog lets the user choose too.
Only the pins its wiring names are its own: a WS2812 strip needs MOSI alone, a MAX7219 no DC or
RESET, so the other roles of the pin choice stay free for the rest of the program. A module that
answers (the RC522) needs MISO as well: not chosen in the dialog, it is the one of the chosen
SCK/MOSI's bus (``SpiBusPins.miso_for``).

A module on plain GPIO (``bus = "gpio"``: a DS1302, whose driver works its three lines bit by
bit) takes any free pins, one per role of its wiring (``{clk}``, ``{dat}``…). By default they
are the first GPIO of the chip that nothing else is likely to need (see ``free_gpio``).

Planning only reads; nothing is written until ``apply``.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path, PurePosixPath

import jinja2
import tomlkit
from tomlkit.exceptions import TOMLKitError

from nightexpress.i18n import _, localized
from nightexpress.models.entities import (
    BoardDefinition,
    ChipPins,
    GpioPinChoice,
    I2cPinChoice,
    SpiPinChoice,
)
from nightexpress.models.entities.language import localized_texts
from nightexpress.services.cargo_workspace import nearest_file
from nightexpress.services.file_service import FileService
from nightexpress.services.pin_catalog import load_chip_pins

DESCRIPTION_FILE = "module.toml"
MAIN_RS = PurePosixPath("src/main.rs")
CARGO_TOML = PurePosixPath("Cargo.toml")
CARGO_CONFIG = PurePosixPath(".cargo/config.toml")
# What the drivers and the inserted code use, with the versions the templates use.
DEPENDENCIES = {
    "embedded-hal": "1.0",
    "embedded-hal-bus": "0.3",  # one I2C bus shared by several modules (not needed on SPI)
    "defmt": "1.0",
    "defmt-rtt": "1.0",
}
DEFMT_LINK_ARG = "link-arg=-Tdefmt.x"

# The pins a module is wired to: an I2C bus, an SPI bus with its control lines, or plain GPIO.
PinChoice = I2cPinChoice | SpiPinChoice | GpioPinChoice
# Pins a module on plain GPIO is not given by default: SWD and JTAG (the ST-Link, and on F1 the
# JTAG pins stay taken after reset), USB, the crystals and BOOT1.
_NOT_FOR_GPIO_MODULES = frozenset(
    {"PA13", "PA14", "PA15", "PB3", "PB4", "PA11", "PA12", "PC14", "PC15", "PH0", "PH1", "PB2"}
)
_PIN_USE_RE = r"\b{p}\.(P[A-K]\d+)\b"

_INIT_RE = re.compile(r"^(?P<indent>[ \t]*)let\s+(?:mut\s+)?(?P<p>\w+)\s*=\s*embassy_stm32::init\(")
_CHAR_RE = re.compile(r"'(?:\\(?:u\{[0-9A-Fa-f]+\}|x[0-9A-Fa-f]{2}|.)|[^\\'])'")
_LOOP_RE = re.compile(r"^(?P<indent>[ \t]*)loop\s*\{\s*(//.*)?$")
_INNER_ATTRIBUTE_RE = re.compile(r"^#!\[")
# let i2c1 = core::cell::RefCell::new(embassy_stm32::i2c::I2c::new_blocking(p.I2C1, p.PB6, p.PB7,
# The comment on the `mod` lines this adds; projects from before the rename say "Add peripheral".
_ADDED_RE = re.compile(r'added by "Add (module|peripheral)"')
_BUS_RE = re.compile(
    r"^(?P<indent>[ \t]*)let\s+(?P<var>\w+)\s*=\s*core::cell::RefCell::new\(\s*"
    r"embassy_stm32::i2c::I2c::new_blocking\(\s*\w+\.(?P<bus>I2C\d+),\s*\w+\.(?P<scl>P[A-K]\d+),"
    r"\s*\w+\.(?P<sda>P[A-K]\d+)",
    re.MULTILINE,
)


class ModuleError(Exception):
    """Why the module cannot be added to this project (shown to the user)."""


@dataclass(frozen=True)
class ModuleDefinition:
    id: str
    name: str
    module: str  # the driver's file name and `mod` name
    bus: str  # "i2c", "spi" or "gpio"
    kind: str  # what the user sees after flashing: "sensor" (RTT), "display" or "light"
    descriptions: Mapping[str, str]
    # module pin -> board pin; "{scl}"/"{sda}" (I2C), "{sck}"/"{mosi}"/"{miso}"/"{cs}"/"{dc}"/
    # "{rst}" (SPI) or any "{role}" (plain GPIO) stand for the chosen pins
    wiring: tuple[tuple[str, str], ...]
    init: str  # Jinja2 snippets
    loop: str
    driver: str  # the Rust source of the driver

    @property
    def description(self) -> str:
        return localized(self.descriptions)

    @property
    def roles(self) -> frozenset[str]:
        """The chosen pins the module is wired to: "scl", "mosi", "cs"…"""
        return frozenset(
            board_pin[1:-1]
            for _module_pin, board_pin in self.wiring
            if re.fullmatch(r"\{\w+\}", board_pin)
        )


@dataclass(frozen=True)
class FileChange:
    path: PurePosixPath  # relative to the project folder
    text: str
    created: bool  # a new file, not a change of one


@dataclass(frozen=True)
class InstallPlan:
    definition: ModuleDefinition
    wiring: tuple[tuple[str, str], ...]  # with the chosen pins
    pins: PinChoice
    shares_bus: bool  # the bus is already there (another module): only the module is added
    changes: tuple[FileChange, ...]
    manual: str  # code the user has to paste because main.rs has no place for it; or ""


def load_modules(directory: Traversable | None = None) -> list[ModuleDefinition]:
    root = directory or resources.files("nightexpress") / "resources" / "modules"
    found = []
    for entry in sorted(root.iterdir(), key=lambda e: e.name):
        description = entry / DESCRIPTION_FILE
        if not entry.is_dir() or not description.is_file():
            continue
        data = tomllib.loads(description.read_text(encoding="utf-8"))
        module = str(data["module"])
        found.append(
            ModuleDefinition(
                id=str(data["id"]),
                name=str(data["name"]),
                module=module,
                bus=str(data["bus"]),
                kind=str(data.get("kind", "display" if data["bus"] == "spi" else "sensor")),
                descriptions=localized_texts(data["description"]),
                wiring=tuple((str(a), str(b)) for a, b in data["wiring"]),
                init=str(data["init"]).strip("\n"),
                loop=str(data["loop"]).strip("\n"),
                driver=(entry / f"{module}.rs").read_text(encoding="utf-8"),
            )
        )
    return found


def used_pins(main: str) -> frozenset[str]:
    """The pins ``main.rs`` already takes from the peripherals (``p.PA0``…)."""
    init = next((m for line in main.splitlines() if (m := _INIT_RE.match(line))), None)
    name = init["p"] if init else "p"
    return frozenset(re.findall(_PIN_USE_RE.format(p=re.escape(name)), main))


def free_gpio(
    board: BoardDefinition, chip: ChipPins, taken: frozenset[str] = frozenset()
) -> list[str]:
    """The chip's GPIO that a module on plain GPIO can have by default: not the SWD/JTAG, USB,
    crystal or BOOT1 pins, not the board's LED, button, UART, I2C and SPI pins (other modules and
    examples use them) and none of ``taken``."""
    reserved = set(_NOT_FOR_GPIO_MODULES) | set(taken)
    if board.led is not None:
        reserved.add(board.led.pin)
    if board.button is not None:
        reserved.add(board.button.pin)
    if board.uart is not None:
        reserved |= {board.uart.tx_pin, board.uart.rx_pin}
    if board.i2c is not None:
        reserved |= {board.i2c.scl_pin, board.i2c.sda_pin}
    if board.spi is not None:
        spi = board.spi
        reserved |= {spi.sck_pin, spi.mosi_pin, spi.cs_pin, spi.dc_pin, spi.rst_pin}
        bus = next((b for b in chip.spi if b.peripheral == spi.peripheral), None)
        if bus is not None:
            reserved.add(bus.miso_for(spi.sck_pin, spi.mosi_pin))
    return [pin for pin in chip.gpio if pin not in reserved]


def default_pins(
    board: BoardDefinition,
    definition: ModuleDefinition,
    chip: ChipPins | None = None,
    taken: frozenset[str] = frozenset(),
) -> PinChoice:
    """The board's usual bus for modules (PB6/PB7 on a Blue Pill; SPI1 on PA5/PA7 for a
    display, with MISO on PA6 from the pin data of the board's ``chip``); for a module on plain
    GPIO, free pins of the ``chip`` that are not ``taken`` yet."""
    if definition.bus == "gpio":
        roles = [b[1:-1] for _m, b in definition.wiring if re.fullmatch(r"\{\w+\}", b)]
        free = free_gpio(board, chip, taken) if chip is not None else []
        if len(free) < len(roles):
            raise ModuleError(
                _("На платі «{board}» не лишилося вільних виводів для {name}.").format(
                    board=board.display_name, name=definition.name
                )
            )
        return GpioPinChoice(tuple(zip(roles, free, strict=False)))
    if definition.bus == "spi":
        if board.spi is None:
            raise ModuleError(
                _("На платі «{board}» не описано шину SPI.").format(board=board.display_name)
            )
        spi = board.spi
        bus = next((b for b in chip.spi if b.peripheral == spi.peripheral), None) if chip else None
        return SpiPinChoice(
            spi.peripheral,
            spi.sck_pin,
            spi.mosi_pin,
            spi.cs_pin,
            spi.dc_pin,
            spi.rst_pin,
            bus.miso_for(spi.sck_pin, spi.mosi_pin) if bus else "",
        )
    if definition.bus != "i2c" or board.i2c is None:
        raise ModuleError(
            _("На платі «{board}» не описано шину I2C.").format(board=board.display_name)
        )
    return I2cPinChoice(board.i2c.peripheral, board.i2c.scl_pin, board.i2c.sda_pin)


def pin_values(pins: PinChoice) -> dict[str, str]:
    """Role -> pin: {"scl", "sda"}, {"sck", "mosi", "miso", "cs", "dc", "rst"} or the roles of
    a module on plain GPIO."""
    if isinstance(pins, GpioPinChoice):
        return dict(pins.pins)
    if isinstance(pins, SpiPinChoice):
        return {
            "sck": pins.sck_pin,
            "mosi": pins.mosi_pin,
            "miso": pins.miso_pin,
            "cs": pins.cs_pin,
            "dc": pins.dc_pin,
            "rst": pins.rst_pin,
        }
    return {"scl": pins.scl_pin, "sda": pins.sda_pin}


def wiring_for(
    definition: ModuleDefinition, pins: PinChoice
) -> tuple[tuple[str, str, str | None], ...]:
    """(module pin, board pin, role) rows; a role ("scl", "sck", "cs"…) marks a pin the user can
    choose."""
    values = pin_values(pins)
    rows = []
    for module_pin, board_pin in definition.wiring:
        role = board_pin.strip("{}")
        role = role if board_pin == f"{{{role}}}" and role in values else None
        rows.append((module_pin, board_pin.format(**values), role))
    return tuple(rows)


def read_main(project_dir: Path, files: FileService | None = None) -> str:
    return _read(files or FileService(), project_dir, MAIN_RS)


def existing_i2c_buses(main: str) -> list[I2cPinChoice]:
    """Buses created by "Add module" in ``main.rs``: a new module can join one of them."""
    return [I2cPinChoice(m["bus"], m["scl"], m["sda"]) for m in _BUS_RE.finditer(main)]


def plan_install(
    project_dir: Path,
    definition: ModuleDefinition,
    board: BoardDefinition,
    files: FileService | None = None,
    pins: PinChoice | None = None,
    workspace_root: Path | None = None,
) -> InstallPlan:
    """What adding ``definition`` on ``pins`` (default: the board's usual bus) changes in the
    project; raises ModuleError if it can't.

    In a Cargo workspace, ``project_dir`` is the member and ``workspace_root`` the folder up to
    which its ``.cargo/config.toml`` is looked for, as Cargo does when building the member.
    """
    files = files or FileService()
    choice = pins
    if choice is None:
        chip = load_chip_pins().get(board.chip_id) if definition.bus != "i2c" else None
        taken = used_pins(read_main(project_dir, files)) if definition.bus == "gpio" else None
        choice = default_pins(board, definition, chip, taken or frozenset())
    values = pin_values(choice)
    wiring = tuple(
        (module_pin, board_pin.format(**values)) for module_pin, board_pin in definition.wiring
    )

    driver_path = PurePosixPath("src") / f"{definition.module}.rs"
    if (project_dir / driver_path).exists():
        raise ModuleError(
            _("{name} уже є в проєкті: {path}.").format(name=definition.name, path=driver_path)
        )
    main = _read(files, project_dir, MAIN_RS)
    if re.search(rf"^\s*mod\s+{definition.module}\b", main, re.MULTILINE):
        raise ModuleError(_("{name} уже додано до проєкту.").format(name=definition.name))

    main_text, manual, shares_bus = _edit_main(main, definition, choice)
    changes = [FileChange(driver_path, definition.driver, created=True)]
    if main_text != main:
        changes.append(FileChange(MAIN_RS, main_text, created=False))
    cargo = _read(files, project_dir, CARGO_TOML)
    if (cargo_text := _with_dependencies(cargo, definition.bus)) != cargo:
        changes.append(FileChange(CARGO_TOML, cargo_text, created=False))
    config_path = _cargo_config(project_dir, workspace_root)
    config = _read(files, project_dir, config_path)
    if (config_text := _with_defmt(config)) != config:
        changes.append(FileChange(config_path, config_text, created=False))
    return InstallPlan(definition, wiring, choice, shares_bus, tuple(changes), manual)


def apply(project_dir: Path, plan: InstallPlan, files: FileService | None = None) -> None:
    files = files or FileService()
    for change in plan.changes:
        files.write_text_atomic(project_dir / change.path, change.text)


# --- main.rs ---------------------------------------------------------------------------------


def _render(snippet: str, values: Mapping[str, str]) -> str:
    return jinja2.Template(snippet, undefined=jinja2.StrictUndefined).render(**values)


def _indented(text: str, indent: str) -> list[str]:
    return [indent + line if line.strip() else "" for line in text.splitlines()]


def _edit_main(main: str, definition: ModuleDefinition, pins: PinChoice) -> tuple[str, str, bool]:
    """``main.rs`` with the module, the set-up and the reading; the code left to paste; whether
    the module joins a bus that is already there."""
    lines = main.splitlines()
    init_at = next((i for i, line in enumerate(lines) if _INIT_RE.match(line)), None)
    name = _INIT_RE.match(lines[init_at]).group("p") if init_at is not None else "p"  # type: ignore[union-attr]
    if isinstance(pins, GpioPinChoice):
        values, bus, shared = _gpio_code(main, name, pins), [], None
    elif isinstance(pins, SpiPinChoice):
        values, bus, shared = _spi_code(main, name, pins, definition.roles), [], None
    else:
        values, bus, shared = _i2c_code(main, name, pins)
    init, loop = _render(definition.init, values), _render(definition.loop, values)
    return _insert(main, lines, init_at, definition, bus, init, loop, shared)


def _spi_code(main: str, name: str, pins: SpiPinChoice, roles: frozenset[str]) -> dict[str, str]:
    """The values for the snippets of a module on SPI, which creates its bus itself; only the
    pins of ``roles`` (the ones it is wired to) must be free."""
    if "miso" in roles and not pins.miso_pin:
        raise ModuleError(
            _("Шина {bus} на цьому чипі не має виводу MISO, а модулю він потрібен.").format(
                bus=pins.peripheral
            )
        )
    used = [pin for role, pin in pin_values(pins).items() if role in roles]
    if len(set(used)) != len(used):
        raise ModuleError(
            _("Кожен вивід модуля має бути окремим: {pins}.").format(pins=", ".join(used))
        )
    taken = [
        what
        for what in (pins.peripheral, *used)
        if re.search(rf"\b{re.escape(name)}\.{what}\b", main)
    ]
    if taken:
        raise ModuleError(
            _(
                "У main.rs уже використано {taken}: модуль не можна підключити до них удруге. "
                "Виберіть інші виводи."
            ).format(taken=", ".join(taken))
        )
    return {"p": name, "bus": pins.peripheral, **pin_values(pins)}


def _gpio_code(main: str, name: str, pins: GpioPinChoice) -> dict[str, str]:
    """The values for the snippets of a module on plain GPIO: its pins must be apart and free."""
    used = [pin for _role, pin in pins.pins]
    if len(set(used)) != len(used):
        raise ModuleError(
            _("Кожен вивід модуля має бути окремим: {pins}.").format(pins=", ".join(used))
        )
    taken = [pin for pin in used if pin in used_pins(main)]
    if taken:
        raise ModuleError(
            _(
                "У main.rs уже використано {taken}: модуль не можна підключити до них удруге. "
                "Виберіть інші виводи."
            ).format(taken=", ".join(taken))
        )
    return {"p": name, **dict(pins.pins)}


def _i2c_code(
    main: str, name: str, pins: I2cPinChoice
) -> tuple[dict[str, str], list[str], re.Match[str] | None]:
    """The values for the snippets, the lines that create the bus (none when another module
    already did: ``shared``) and that bus."""
    bus_var = pins.peripheral.lower()
    shared = next((m for m in _BUS_RE.finditer(main) if m["bus"] == pins.peripheral), None)
    if shared is not None:
        if (shared["scl"], shared["sda"]) != (pins.scl_pin, pins.sda_pin):
            raise ModuleError(
                _(
                    "{bus} уже підключено до {scl}/{sda}. Виберіть ці виводи, щоб модуль став "
                    "на ту саму шину, або іншу шину I2C."
                ).format(bus=pins.peripheral, scl=shared["scl"], sda=shared["sda"])
            )
        bus_var = shared["var"]
    else:
        used = re.compile(
            rf"\b{re.escape(name)}\.({pins.peripheral}|{pins.scl_pin}|{pins.sda_pin})\b"
        )
        if used.search(main):
            raise ModuleError(
                _(
                    "У main.rs уже використано {bus} або виводи {scl}/{sda}: модуль не можна "
                    "підключити до них удруге."
                ).format(bus=pins.peripheral, scl=pins.scl_pin, sda=pins.sda_pin)
            )
    values = {
        "p": name,
        "bus": pins.peripheral,
        "scl": pins.scl_pin,
        "sda": pins.sda_pin,
        "i2c": f"embedded_hal_bus::i2c::RefCellDevice::new(&{bus_var})",
    }
    bus = (
        []
        if shared is not None
        else [
            f"// {pins.peripheral}: SCL = {pins.scl_pin}, SDA = {pins.sda_pin}, shared by the "
            'modules on it (added by "Add module").',
            f"let {bus_var} = core::cell::RefCell::new(embassy_stm32::i2c::I2c::new_blocking(",
            f"    {name}.{pins.peripheral}, {name}.{pins.scl_pin}, {name}.{pins.sda_pin}, "
            "Default::default(),",
            "));",
        ]
    )
    return values, bus, shared


def _statement_end(lines: list[str], start: int) -> int:
    """The line where the statement that begins on ``start`` ends: its ``;`` outside brackets,
    strings and comments (``embassy_stm32::init(...)`` may span several lines)."""
    depth = 0
    for i in range(start, len(lines)):
        line, j, quote = lines[i], 0, None
        while j < len(line):
            char = line[j]
            if quote is not None:
                if char == "\\":
                    j += 1
                elif char == quote:
                    quote = None
            elif line.startswith("//", j):
                break
            elif char == '"':
                quote = char
            elif char == "'" and (literal := _CHAR_RE.match(line, j)):
                j = literal.end() - 1  # a char like '(' ('a without the closing ' is a lifetime)
            elif char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
            elif char == ";" and depth <= 0:
                return i
            j += 1
    return start


def _insert(
    main: str,
    lines: list[str],
    init_at: int | None,
    definition: ModuleDefinition,
    bus: list[str],
    init: str,
    loop: str,
    shared: re.Match[str] | None,
) -> tuple[str, str, bool]:
    """Put the bus, the set-up and the reading into ``lines`` (main.rs), with the ``mod``."""
    manual: list[str] = []
    loop_at = None
    init_end = _statement_end(lines, init_at) if init_at is not None else None
    if init_end is not None:
        loop_at = next(
            (i for i in range(init_end + 1, len(lines)) if _LOOP_RE.match(lines[i])), None
        )
    if init_at is None or loop_at is None:
        manual = [*bus, *([""] if bus else []), init, "", "// " + _("на початку циклу loop:"), loop]
    else:
        loop_indent = _LOOP_RE.match(lines[loop_at]).group("indent") + "    "  # type: ignore[union-attr]
        lines[loop_at + 1 : loop_at + 1] = [*_indented(loop, loop_indent), ""]
        if shared is not None:
            # The bus is above the loop, so its lines have not moved: after its closing "));".
            at = main[: shared.start()].count("\n")
            at = next(i for i in range(at, len(lines)) if lines[i].rstrip().endswith(");"))
            indent = shared["indent"]
            lines[at + 1 : at + 1] = ["", *_indented(init, indent)]
        else:
            indent = _INIT_RE.match(lines[init_at]).group("indent")  # type: ignore[union-attr]
            head = [*_indented("\n".join(bus), indent), ""] if bus else []
            block = [*head, *_indented(init, indent)]
            lines[init_end + 1 : init_end + 1] = ["", *block]  # type: ignore[operator]

    # `mod` and the RTT transport go right after the inner attributes (#![no_std], #![no_main]).
    head = [f'mod {definition.module}; // the driver, added by "Add module"']
    if not re.search(r"\bdefmt_rtt\b", main):
        head.append("use defmt_rtt as _; // defmt messages go to the debug probe (the RTT tab)")
    attributes = [i for i, line in enumerate(lines) if _INNER_ATTRIBUTE_RE.match(line)]
    modules = [i for i, line in enumerate(lines) if _ADDED_RE.search(line)
               and line.startswith("mod ")]  # fmt: skip
    if modules:  # next to the modules added before
        lines[modules[-1] + 1 : modules[-1] + 1] = head
    else:
        at = attributes[-1] + 1 if attributes else 0
        lines[at:at] = ["", *head] if attributes else [*head, ""]
    text = "\n".join(lines) + ("\n" if main.endswith("\n") else "")
    return text, "\n".join(manual), shared is not None


# --- Cargo.toml and .cargo/config.toml -------------------------------------------------------


def _cargo_config(project_dir: Path, workspace_root: Path | None) -> PurePosixPath:
    """The ``.cargo/config.toml`` Cargo uses for ``project_dir``, relative to it: its own, or
    the nearest one in a folder above it up to ``workspace_root``."""
    return nearest_file(project_dir, CARGO_CONFIG, workspace_root)


def _read(files: FileService, project_dir: Path, relative: PurePosixPath) -> str:
    path = project_dir / relative
    if not path.is_file():
        raise ModuleError(_("У проєкті немає файлу {path}.").format(path=relative))
    return files.read_text(path)


def _parse(text: str, relative: PurePosixPath) -> tomlkit.TOMLDocument:
    try:
        return tomlkit.parse(text)
    except TOMLKitError as exc:
        raise ModuleError(
            _("{path} містить помилку: {error}").format(path=relative, error=exc)
        ) from exc


def _with_dependencies(cargo: str, bus: str) -> str:
    doc = _parse(cargo, CARGO_TOML)
    dependencies = doc.get("dependencies")
    if dependencies is None:
        dependencies = tomlkit.table()
        doc["dependencies"] = dependencies
    for crate, version in DEPENDENCIES.items():
        if crate == "embedded-hal-bus" and bus != "i2c":
            continue
        if crate not in dependencies:
            dependencies[crate] = version
    return tomlkit.dumps(doc)


def _with_defmt(config: str) -> str:
    doc = _parse(config, CARGO_CONFIG)
    target = doc.get("build", {}).get("target")
    if not isinstance(target, str):
        raise ModuleError(_("У .cargo/config.toml не вказано build.target."))
    table = doc.setdefault("target", tomlkit.table(is_super_table=True)).setdefault(
        target, tomlkit.table()
    )
    flags = table.get("rustflags")
    if flags is None:
        table["rustflags"] = ["-C", "link-arg=-Tlink.x", "-C", DEFMT_LINK_ARG]
    elif DEFMT_LINK_ARG not in list(flags):
        flags.extend(["-C", DEFMT_LINK_ARG])
    env = doc.setdefault("env", tomlkit.table())
    if "DEFMT_LOG" not in env:
        env["DEFMT_LOG"] = "info"
    return tomlkit.dumps(doc)
