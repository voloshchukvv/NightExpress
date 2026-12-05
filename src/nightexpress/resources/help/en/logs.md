# Logs: RTT and UART

There are two ways to see what the program prints.

## RTT: through the ST-Link, no extra wires

With **RTT** (Real-Time Transfer) the program writes its messages into a buffer in its own memory, and the [ST-Link](help:stlink) reads them over the same SWD wires. No adapter and no extra pins.

1. Create a project from the **RTT Hello** example: it already uses `defmt` and `defmt-rtt`. Or add a [module](help:modules) to the project: it adds them by itself.
2. Write in the code:

   ```rust
   defmt::info!("temperature: {}", t);
   defmt::warn!("pressure out of range");
   ```

3. **Build and flash** through the ST-Link: the **RTT** tab opens by itself and shows the messages.

`defmt` messages are compressed: they take little room and time on the board, and probe-rs decodes them on the computer.

## The UART monitor: through a USB-UART adapter

The classic way: the program writes to a UART, and a [USB-UART adapter](help:usb_ttl) passes it to the computer.

1. Create a project from the **Serial Hello** example.
2. Wire the adapter to the board's UART: **board TX → adapter RX**, **board RX → adapter TX**, **GND → GND**. The pins of your board are in the example's code and on the Target panel.
3. Choose the adapter on the **UART** tab and the speed (115200 in the example), and press "Connect".

The monitor shows text or bytes (HEX) and can send lines to the board.

## Which one

- You have an ST-Link: **RTT**, fast, no wires, coloured by message level.
- The program has to talk to another device (a modem, GPS, a program on the computer): **UART**.
