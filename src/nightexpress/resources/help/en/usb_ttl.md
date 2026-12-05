# USB-TTL and the UART bootloader

Every STM32 has a built-in **bootloader** that can receive a program over UART. So a board can be flashed with an ordinary USB-UART adapter, without an ST-Link.

This way is slower and less handy: BOOT0 has to be switched every time, and [debugging](help:debugging) and [RTT](help:logs) need an ST-Link. But as a fallback it saves the day.

## The adapter

Any USB-UART adapter will do: **CH340**, **CP2102**, **FT232**, **PL2303**.

- If the adapter has a level switch or jumper, set it to **3.3V**. The PA9/PA10 inputs of most STM32s tolerate 5 V, but 3.3 V is safer.
<!-- only: windows -->
- Windows may need the driver of the adapter's chip (CH340 or CP210x).
<!-- end -->

## The wires

The wires **cross**: the adapter's transmitter goes to the chip's receiver, and back.

| Adapter | Board | What it is |
|---|---|---|
| TX | PA10 | the chip's RX (USART1) |
| RX | PA9 | the chip's TX (USART1) |
| GND | GND | common ground |
| 3.3V | 3.3V | only if the board has no other power |

The **Target** panel on the right shows these pins for your board when an adapter is chosen.

## Flashing

1. Connect the adapter and choose it in the **Choose device** menu.
2. Press **Build and flash**. NightExpress asks you to start the bootloader:
   - **BOOT0 = 1**: on the Blue Pill move the top jumper to 1; on the Black Pill and WeAct boards hold the BOOT0 button;
   - press and release **Reset**.
3. After writing, **set BOOT0 back to 0** (the jumper back, or release the button) and press Reset: your program starts.

## Which boards

- **STM32F1** (Blue Pill, Blue Pill Plus, Nucleo-F103RB) and **STM32F4** (Black Pill, WeAct F405/F412/F446, F407/F429 boards): yes, through USART1 on PA9/PA10.
- **The small G030/G031/C011 boards** (TSSOP20): no, they have no BOOT0 pin; flash them [with an ST-Link](help:stlink).
- **Other new boards** (G0, G4, H5, H7, U5, WB): only through an ST-Link in NightExpress for now.

## When it does not work

- **The bootloader does not answer**: most often TX and RX are swapped. Swap them.
- Check that BOOT0 = 1 exactly **while** Reset is pressed. The Blue Pill's jumper must sit firmly.
- Disconnect anything else from PA9/PA10 (a display, a module).
- Another program (a terminal, the Arduino IDE) may keep the port busy: close it. NightExpress frees its own UART monitor by itself.
