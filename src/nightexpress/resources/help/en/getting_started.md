# Getting started

NightExpress builds a Rust program for an STM32 microcontroller and writes it into the chip. Getting from an empty folder to a program running on the board takes a few minutes.

## 1. Create a project

**File → New project** (<kbd>Ctrl+N</kbd>):

1. Give the project a name and pick a folder.
2. Find your board. The easiest way is the marking on the chip, e.g. `STM32F103C8T6`. On the right you see what the board has: the core clock, the memory, external flash and so on (see [Choosing a board](help:boards)).
3. Pick a template: "Blink" blinks the LED and is the best first check.

## 2. Connect the board

There are three ways to put the program into the chip. The best one is an ST-Link:

| Way | What you need | When |
|---|---|---|
| [ST-Link (SWD)](help:stlink) | an ST-Link programmer (about $3–5) or a Nucleo board | whenever you can: the fastest, with a chip check, debugging and the RTT log |
| [USB-TTL](help:usb_ttl) | a USB-UART adapter (CH340, CP2102, FT232) | no ST-Link, an F1 or F4 board |
| [USB DFU](help:usb_dfu) | just a USB cable | F4 boards with their own USB socket (Black Pill and others) |

A connected device shows up in the **Choose device** menu on the right of the toolbar. When there is only one, NightExpress picks it. The **Target** panel on the right shows which wires go where for your board.

## 3. Build and flash

- **Build** (<kbd>Ctrl+B</kbd>) only compiles: check that the code has no errors.
- **Build and flash** (<kbd>Ctrl+U</kbd>) compiles and writes the chip. The board then restarts and runs the program.

The first build may take a few minutes: Rust downloads its tools and libraries. Later builds take seconds.

## 4. Next

- [Logs: RTT and UART](help:logs): see what the program prints.
- [Debugging](help:debugging): stop the program on a line and look at its variables.
- [Modules](help:modules): add a sensor or a display from one menu item.
- [When something does not work](help:troubleshooting).
