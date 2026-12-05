# Choosing a board

## The chip's marking

Everything you need to know about the chip is written on it. For example, **STM32F103C8T6**:

| Part | Meaning |
|---|---|
| `STM32` | ST's microcontroller family |
| `F1` | the series: F1, F4 are the classics; G0, C0 simple and cheap; G4 for motor control; H5, H7 the fastest; U5 low power; WB, WBA with Bluetooth |
| `03` | the line within the series |
| `C` | the pin count: F 20, K 32, C 48, R 64, V 100, Z 144, I 176 |
| `8` | the flash size: 6 32 KB, 8 64 KB, B 128 KB, C 256 KB, E 512 KB, G 1 MB, I 2 MB |
| `T6` | the package and temperature range: not important for the program |

In the new project wizard you can simply type the marking from the chip: the board is found.

## The board card

On the right of the list of boards you see:

- **The core and its clock**, e.g. Cortex-M7 up to 480 MHz. After a start the program runs from the internal oscillator, slower, until you set the clock up.
- **Flash (ROM)**: how much room there is for the program.
- **RAM**: the memory for variables and the stack.
- **What is on the board**: external flash, a display, a microSD slot, the USB socket, a crystal, a built-in ST-Link.

## "The board is not verified on hardware yet"

Such boards are described from their documentation and photos but have not been tried on a real board yet. Most often everything works. If not, check the LED pin in `src/main.rs`: it may be wrong.

## "A different chip is connected"

When flashing through an ST-Link, NightExpress checks the chip's ID. If it does not match the project's board, flashing is cancelled: compare the marking on the chip with the chosen board.

## A board with another chip

If you picked the wrong board, **Build → Change board** moves the project to another one: NightExpress changes the build settings and shows which pins in the code to check.
