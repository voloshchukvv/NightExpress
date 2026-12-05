# Gdy coś nie działa

## Kompilacja

| Co widzisz | Co zrobić |
|---|---|
| Pierwsza kompilacja długo „wisi” | rustup pobiera toolchain, a cargo biblioteki. To trwa kilka minut, tylko za pierwszym razem. |
| „Nie znaleziono cargo” | Zainstaluj Rusta z rustup.rs i uruchom NightExpress ponownie. **Pomoc → Sprawdź narzędzia Rusta** pokaże, czego brakuje. |
| Błędy w kodzie | Karta **Problemy**: kliknięcie otwiera wiersz. F8 / <kbd>Shift+F8</kbd> przechodzą do następnego / poprzedniego. |
| Program nie mieści się w pamięci flash | Przełącz profil na **release** (mniejszy kod) albo usuń to, co niepotrzebne. Panel „Cel” pokazuje, ile jest zajęte. |

## Wgrywanie

| Co widzisz | Co zrobić |
|---|---|
<!-- only: windows -->
| Nie znaleziono ST-Linka | Kabel, port USB, sterownik w Windows. Zobacz [ST-Link](help:stlink). |
<!-- end -->
<!-- only: mac, linux -->
| Nie znaleziono ST-Linka | Kabel, port USB. Zobacz [ST-Link](help:stlink). |
<!-- end -->
| ST-Link jest zajęty | Zamknij STM32CubeIDE, CubeProgrammer, OpenOCD, inny probe-rs. |
| Układ nie odpowiada | Przewody SWDIO/SWCLK/GND, zasilanie, **BOOT0 = 0**. Jeśli program wyłączył SWD, wgrywaj, trzymając Reset. |
| Podłączono inny układ | Wybrano złą płytkę: porównaj oznaczenie na układzie. Zobacz [Wybór płytki](help:boards). |
| Bootloader UART milczy | Zamień TX i RX, sprawdź BOOT0 = 1 podczas Reset. Zobacz [USB-TTL](help:usb_ttl). |
<!-- only: windows -->
| Urządzenie DFU się nie pojawia | Jeszcze raz BOOT0 + Reset, inny kabel; w Windows sterownik WinUSB. Zobacz [USB DFU](help:usb_dfu). |
<!-- end -->
<!-- only: mac, linux -->
| Urządzenie DFU się nie pojawia | Jeszcze raz BOOT0 + Reset, inny kabel. Zobacz [USB DFU](help:usb_dfu). |
<!-- end -->

## Po wgraniu

| Co widzisz | Co zrobić |
|---|---|
| Dioda LED nie miga | Sprawdź pin diody LED w `src/main.rs`; na Blue Pill ustaw z powrotem BOOT0 = 0 i naciśnij Reset. |
| Karta RTT jest pusta | Program musi używać `defmt-rtt` (przykład RTT Hello) i musi być wgrany przez ST-Link. |
| Śmieci w monitorze UART | Zła prędkość: ustaw taką jak w kodzie (zwykle 115200). |
| Moduł nie odpowiada | Zasilanie 3.3V, niezamienione SCL/SDA, adres modułu. Zobacz [Moduły](help:modules). |

## Debugowanie

| Co widzisz | Co zrobić |
|---|---|
| Punkt przerwania jest szary lub na innym wierszu | Po optymalizacji ten wiersz nie ma kodu: punkt przechodzi na następny. Zobacz [Debugowanie](help:debugging). |
| Zmienne są „optimized out” | Przełącz profil na **dev**. |
