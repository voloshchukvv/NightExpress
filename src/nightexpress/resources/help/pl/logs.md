# Logi: RTT i UART

Są dwa sposoby, aby zobaczyć, co wypisuje program.

## RTT: przez ST-Link, bez dodatkowych przewodów

Przy **RTT** (Real-Time Transfer) program zapisuje komunikaty do bufora we własnej pamięci, a [ST-Link](help:stlink) odczytuje je tymi samymi przewodami SWD. Bez adaptera i bez dodatkowych pinów.

1. Utwórz projekt z przykładu **RTT Hello**: używa już `defmt` i `defmt-rtt`. Albo dodaj do projektu [moduł](help:modules): doda je sam.
2. Napisz w kodzie:

   ```rust
   defmt::info!("temperature: {}", t);
   defmt::warn!("pressure out of range");
   ```

3. **Kompiluj i wgraj** przez ST-Link: karta **RTT** otworzy się sama i pokaże komunikaty.

Komunikaty `defmt` są skompresowane: zajmują mało miejsca i czasu na płytce, a probe-rs dekoduje je na komputerze.

## Monitor UART: przez adapter USB-UART

Klasyczny sposób: program pisze do UART, a [adapter USB-UART](help:usb_ttl) przekazuje to do komputera.

1. Utwórz projekt z przykładu **Serial Hello**.
2. Podłącz adapter do UART płytki: **TX płytki → RX adaptera**, **RX płytki → TX adaptera**, **GND → GND**. Piny Twojej płytki są w kodzie przykładu i na panelu „Cel”.
3. Wybierz adapter na karcie **UART** i prędkość (w przykładzie 115200), a potem naciśnij „Połącz”.

Monitor pokazuje tekst lub bajty (HEX) i potrafi wysyłać wiersze do płytki.

## Który wybrać

- Masz ST-Link: **RTT**, szybko, bez przewodów, z kolorami według poziomu komunikatu.
- Program ma rozmawiać z innym urządzeniem (modemem, GPS, programem na komputerze): **UART**.
