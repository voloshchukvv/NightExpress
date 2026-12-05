# ST-Link (SWD)

ST-Link to programator i debuger firmy ST. Komunikuje się z układem przez **SWD**: dwa przewody sygnałowe plus masa. To główny sposób pracy z NightExpress: wgrywanie ze sprawdzeniem układu, [debugowanie](help:debugging) i [log RTT](help:logs) działają tylko przez niego.

## Rodzaje ST-Linka

- **ST-Link V2 „pendrive”**: tani programator w metalowej obudowie. Nazwy pinów są nadrukowane na obudowie, a ich kolejność różni się między partiami, więc **zawsze czytaj napis na obudowie**, a nie schemat z internetu.
- **ST-Link V2 / V3 od ST**: oryginalne programatory ze złączem 20-pinowym.
- **Płytka Nucleo**: ST-Link jest wbudowany w górną część płytki.

## Przewody

| ST-Link | Płytka | Pin układu |
|---|---|---|
| SWDIO | DIO / IO / SWDIO | PA13 |
| SWCLK | CLK / SWCLK | PA14 |
| GND | GND / G | — |
| 3.3V | 3V3 / 3.3 | — (zasilanie, patrz niżej) |

Większość płytek ma do tego osobne 4-pinowe złącze przy krawędzi:

- **Blue Pill**: złącze na końcu płytki, `3.3 IO CLK GND` (lub `3V3 DIO DCLK GND`).
- **Black Pill i płytki WeAct**: złącze `3V3 DIO CLK GND` (na niektórych odwrotnie: `GND CLK DIO 3V3`). Kolejność jest zawsze nadrukowana na płytce.
- **Płytki z długimi listwami (F407, H743 core i inne)**: szukaj PA13 i PA14 albo osobnego złącza SWD (często 2×10 „JTAG” lub 4-pinowego).
- **Nucleo**: nic nie trzeba łączyć: podłącz płytkę do USB górnym złączem. Zworki **CN2** muszą być założone (tak jak z fabryki).

Przewód **RST** (NRST) jest opcjonalny. Pomaga, gdy program wyłączył SWD (patrz niżej).

## Zasilanie

- Jeśli płytka **nie ma** innego zasilania, ST-Link zasila ją przez **3.3V**.
- Jeśli płytka jest już zasilana z własnego USB lub zasilacza, podłącz tylko **SWDIO, SWCLK i GND**. Dwa źródła 3,3 V naraz to zły pomysł.
- **Nigdy** nie podłączaj **5V** ST-Linka do pinu 3,3 V.

## Zworka BOOT0

Dla ST-Linka **BOOT0 musi być 0** (na Blue Pill: górna zworka w pozycji 0). Przy 1 układ po resecie uruchamia wbudowany bootloader zamiast Twojego programu.

## Wgrywanie

1. Podłącz ST-Link do komputera i do płytki.
2. Wybierz go w menu **Wybierz urządzenie**: nazywa się „ST-Link”.
3. **Kompiluj i wgraj**. NightExpress najpierw sprawdza, czy na płytce jest układ, dla którego skompilowano projekt, a potem zapisuje i weryfikuje program.

## Gdy nie działa

- **„Nie znaleziono ST-Linka”**: inny kabel lub port USB.
<!-- only: windows -->
  Windows może wymagać sterownika ST-Link (STSW-LINK009).
<!-- end -->
<!-- only: linux -->
  Linux wymaga reguł udev z probe-rs.
<!-- end -->
- **„ST-Link jest zajęty”**: zamknij STM32CubeIDE, STM32CubeProgrammer, OpenOCD lub inny probe-rs.
- **„Układ nie odpowiada”**: sprawdź przewody (SWDIO i SWCLK często są zamienione), zasilanie i BOOT0 = 0.
- **Program wyłączył SWD** (użył PA13/PA14 do czegoś innego albo usypia układ): przytrzymaj przycisk Reset płytki, naciśnij „Kompiluj i wgraj” i puść Reset sekundę później. Albo połącz RST ST-Linka z NRST płytki.
- **ST-Link V2 „pendrive” nie działa z nowymi układami**: zaktualizuj jego firmware narzędziem ST (ST-LinkUpgrade).
- **Podłączono inny układ**: projekt ma złą płytkę. Zobacz [Wybór płytki](help:boards).
