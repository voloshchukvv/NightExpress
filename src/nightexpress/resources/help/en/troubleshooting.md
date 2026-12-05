# When something does not work

## Building

| What you see | What to do |
|---|---|
| The first build "hangs" for long | rustup downloads the toolchain and cargo the libraries. It takes a few minutes, the first time only. |
| "cargo not found" | Install Rust from rustup.rs and restart NightExpress. **Help → Check the Rust tools** shows what is missing. |
| Errors in the code | The **Problems** tab: a click opens the line. F8 / <kbd>Shift+F8</kbd> go to the next / previous one. |
| The program does not fit into flash | Switch the profile to **release** (smaller code) or remove what is not needed. The Target panel shows how much is used. |

## Flashing

| What you see | What to do |
|---|---|
<!-- only: windows -->
| ST-Link not found | The cable, the USB port, the driver on Windows. See [ST-Link](help:stlink). |
<!-- end -->
<!-- only: mac, linux -->
| ST-Link not found | The cable, the USB port. See [ST-Link](help:stlink). |
<!-- end -->
| ST-Link is busy | Close STM32CubeIDE, CubeProgrammer, OpenOCD, another probe-rs. |
| The chip does not respond | The SWDIO/SWCLK/GND wires, the power, **BOOT0 = 0**. If the program turned SWD off, flash while holding Reset. |
| A different chip is connected | The wrong board is chosen: compare the marking on the chip. See [Choosing a board](help:boards). |
| The UART bootloader is silent | Swap TX and RX, check BOOT0 = 1 during Reset. See [USB-TTL](help:usb_ttl). |
<!-- only: windows -->
| The DFU device does not show up | BOOT0 + Reset again, another cable; on Windows the WinUSB driver. See [USB DFU](help:usb_dfu). |
<!-- end -->
<!-- only: mac, linux -->
| The DFU device does not show up | BOOT0 + Reset again, another cable. See [USB DFU](help:usb_dfu). |
<!-- end -->

## After flashing

| What you see | What to do |
|---|---|
| The LED does not blink | Check the LED pin in `src/main.rs`; on the Blue Pill set BOOT0 back to 0 and press Reset. |
| The RTT tab is empty | The program must use `defmt-rtt` (the RTT Hello example), and it must be flashed through an ST-Link. |
| Garbage in the UART monitor | The wrong speed: set the one in the code (usually 115200). |
| A module does not answer | 3.3V power, SCL/SDA not swapped, the module's address. See [Modules](help:modules). |

## Debugging

| What you see | What to do |
|---|---|
| A breakpoint is grey or on another line | That line has no code after optimisation: the breakpoint goes to the next one. See [Debugging](help:debugging). |
| Variables are "optimized out" | Switch the profile to **dev**. |
