# ST-Link (SWD)

The ST-Link is ST's programmer and debugger. It talks to the chip over **SWD**: two signal wires plus ground. It is the main way to work with NightExpress: flashing with a chip check, [debugging](help:debugging) and the [RTT log](help:logs) only work through it.

## Kinds of ST-Link

- **ST-Link V2 "dongle"**: an inexpensive programmer in a metal case. The pin names are printed on the case and their order differs between batches, so **always read the label on the case**, not a diagram from the internet.
- **ST-Link V2 / V3 from ST**: the original programmers, with a 20-pin connector.
- **Nucleo board**: the ST-Link is built into the top part of the board.

## The wires

| ST-Link | Board | Chip pin |
|---|---|---|
| SWDIO | DIO / IO / SWDIO | PA13 |
| SWCLK | CLK / SWCLK | PA14 |
| GND | GND / G | — |
| 3.3V | 3V3 / 3.3 | — (power, see below) |

Most boards have a separate 4-pin header for them at an edge:

- **Blue Pill**: the header at the end of the board, `3.3 IO CLK GND` (or `3V3 DIO DCLK GND`).
- **Black Pill and WeAct boards**: a `3V3 DIO CLK GND` header (reversed on some: `GND CLK DIO 3V3`). The order is always printed on the board.
- **Boards with long headers (F407, H743 core and others)**: look for PA13 and PA14, or a separate SWD connector (often a 2×10 "JTAG" one or a 4-pin one).
- **Nucleo**: nothing to wire: plug the board into USB by its top connector. The **CN2** jumpers must be on (as they come from the factory).

The **RST** (NRST) wire is optional. It helps when the program has turned SWD off (see below).

## Power

- If the board has **no** other power, the ST-Link powers it through **3.3V**.
- If the board is already powered from its own USB or a supply, connect only **SWDIO, SWCLK and GND**. Two 3.3 V sources together are not a good idea.
- **Never** connect the ST-Link's **5V** to a 3.3 V pin.

## The BOOT0 jumper

For the ST-Link, **BOOT0 must be 0** (on the Blue Pill: the top jumper at 0). At 1 the chip starts its built-in bootloader after a reset instead of your program.

## Flashing

1. Connect the ST-Link to the computer and to the board.
2. Choose it in the **Choose device** menu: it is called "ST-Link".
3. **Build and flash**. NightExpress first checks that the board has the chip the project is built for, then writes and verifies the program.

## When it does not work

- **"ST-Link not found"**: another cable or USB port.
<!-- only: windows -->
  Windows may need the ST-Link driver (STSW-LINK009).
<!-- end -->
<!-- only: linux -->
  Linux needs the udev rules of probe-rs.
<!-- end -->
- **"ST-Link is busy"**: close STM32CubeIDE, STM32CubeProgrammer, OpenOCD or another probe-rs.
- **"The chip does not respond"**: check the wires (SWDIO and SWCLK are often swapped), the power and BOOT0 = 0.
- **The program turned SWD off** (used PA13/PA14 for something else, or sleeps): hold the board's Reset button, press "Build and flash" and release Reset a second later. Or wire the ST-Link's RST to the board's NRST.
- **An ST-Link V2 dongle does not work with new chips**: update its firmware with ST's tool (ST-LinkUpgrade).
- **A different chip is connected**: the project has the wrong board. See [Choosing a board](help:boards).
