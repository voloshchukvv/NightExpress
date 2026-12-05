# USB DFU: USB płytki

Układy **STM32F4** mają bootloader, który działa przez własne USB układu (tryb **DFU**). Płytki z takim układem i gniazdem USB programuje się samym kablem: bez ST-Linka i bez adaptera.

## Które płytki

- **Black Pill** (STM32F401, STM32F411);
- **WeAct F405 / F412 / F446** (64-pinowe płytki core);
- płytki **STM32F407** i **STM32F429** z gniazdem USB podłączonym do PA11/PA12.

Płytki **STM32F1** (Blue Pill) tego nie potrafią: ich bootloader nie ma DFU.

## Jednorazowo

NightExpress wgrywa program narzędziem **dfu-util**:

<!-- only: mac -->
- **macOS:** `brew install dfu-util`
<!-- end -->
<!-- only: linux -->
- **Linux:** `sudo apt install dfu-util` (lub pakiet Twojej dystrybucji); aby działało bez sudo — reguła udev dla `0483:df11`.
<!-- end -->
<!-- only: windows -->
- **Windows:** zainstaluj dfu-util i sterownik **WinUSB** dla urządzenia „STM32 BOOTLOADER” (najłatwiej narzędziem Zadig).
<!-- end -->

Bez dfu-util NightExpress podpowie, jak go zainstalować.

## Wgrywanie

1. Podłącz płytkę kablem USB (takim, który przesyła dane, a nie tylko zasilanie).
2. Uruchom bootloader:
   - **przytrzymaj BOOT0**;
   - naciśnij i puść **Reset (NRST)**;
   - **puść BOOT0**.
3. W menu **Wybierz urządzenie** pojawi się **STM32 BOOTLOADER**: wybierz je.
4. **Kompiluj i wgraj**. Po zapisie program uruchomi się sam.

## Gdy nie działa

- **Urządzenie się nie pojawia**: powtórz krok 2, trzymaj BOOT0 dłużej, naciśnij Reset jeszcze raz. Niektóre Black Pille nie łapią za pierwszym razem: to przypadłość płytki, spróbuj kilka razy.
- Inny kabel lub port USB (nie przez hub).
<!-- only: windows -->
- W Windows bez sterownika WinUSB dfu-util nie widzi urządzenia.
<!-- end -->
- Nawet jeśli program na płytce zepsuł USB lub zegary, bootloader i tak uruchomi się po BOOT0 + Reset: DFU nie zależy od Twojego programu.
