# USB DFU: the board's USB

**STM32F4** chips have a bootloader that works over the chip's own USB (the **DFU** mode). Boards with such a chip and a USB socket are flashed with just a cable: no ST-Link and no adapter.

## Which boards

- **Black Pill** (STM32F401, STM32F411);
- **WeAct F405 / F412 / F446** (the 64-pin core boards);
- **STM32F407** and **STM32F429** boards with a USB socket wired to PA11/PA12.

**STM32F1** boards (Blue Pill) cannot do this: their bootloader has no DFU.

## Once

NightExpress flashes with the **dfu-util** tool:

<!-- only: mac -->
- **macOS:** `brew install dfu-util`
<!-- end -->
<!-- only: linux -->
- **Linux:** `sudo apt install dfu-util` (or your distribution's package); to work without sudo, a udev rule for `0483:df11`.
<!-- end -->
<!-- only: windows -->
- **Windows:** install dfu-util and the **WinUSB** driver for the "STM32 BOOTLOADER" device (the easiest way is the Zadig tool).
<!-- end -->

Without dfu-util, NightExpress says how to install it.

## Flashing

1. Connect the board with a USB cable (one that carries data, not only power).
2. Start the bootloader:
   - **hold BOOT0**;
   - press and release **Reset (NRST)**;
   - **release BOOT0**.
3. **STM32 BOOTLOADER** shows up in the **Choose device** menu: choose it.
4. **Build and flash**. After writing, the program starts by itself.

## When it does not work

- **The device does not show up**: repeat step 2, hold BOOT0 longer, press Reset again. Some Black Pills do not make it the first time: a quirk of the board, try a few times.
- Another cable or USB port (not through a hub).
<!-- only: windows -->
- On Windows without the WinUSB driver, dfu-util does not see the device.
<!-- end -->
- If the program on the board broke USB or the clocks, the bootloader still starts after BOOT0 + Reset: DFU does not depend on your program.
