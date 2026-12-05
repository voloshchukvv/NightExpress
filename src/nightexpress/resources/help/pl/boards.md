# Wybór płytki

## Oznaczenie układu

Wszystko, co trzeba wiedzieć o układzie, jest na nim napisane. Na przykład **STM32F103C8T6**:

| Część | Znaczenie |
|---|---|
| `STM32` | rodzina mikrokontrolerów ST |
| `F1` | seria: F1, F4 to klasyka; G0, C0 proste i tanie; G4 do sterowania silnikami; H5, H7 najszybsze; U5 energooszczędne; WB, WBA z Bluetooth |
| `03` | linia w serii |
| `C` | liczba pinów: F 20, K 32, C 48, R 64, V 100, Z 144, I 176 |
| `8` | rozmiar pamięci flash: 6 32 KB, 8 64 KB, B 128 KB, C 256 KB, E 512 KB, G 1 MB, I 2 MB |
| `T6` | obudowa i zakres temperatur: bez znaczenia dla programu |

W kreatorze nowego projektu możesz po prostu wpisać oznaczenie z układu: płytka zostanie znaleziona.

## Karta płytki

Po prawej stronie listy płytek widać:

- **Rdzeń i jego taktowanie**, np. Cortex-M7 do 480 MHz. Po starcie program działa na wewnętrznym oscylatorze, wolniej, dopóki nie skonfigurujesz zegara.
- **Flash (ROM)**: ile jest miejsca na program.
- **RAM**: pamięć na zmienne i stos.
- **Co jest na płytce**: zewnętrzna pamięć flash, wyświetlacz, gniazdo microSD, gniazdo USB, kwarc, wbudowany ST-Link.

## „Płytka nie została jeszcze sprawdzona na sprzęcie”

Takie płytki są opisane na podstawie dokumentacji i zdjęć, ale nie zostały jeszcze wypróbowane na prawdziwej płytce. Najczęściej wszystko działa. Jeśli nie, sprawdź pin diody LED w `src/main.rs`: może być błędny.

## „Podłączono inny układ”

Przy wgrywaniu przez ST-Link NightExpress sprawdza identyfikator układu. Jeśli nie pasuje do płytki projektu, wgrywanie jest anulowane: porównaj oznaczenie na układzie z wybraną płytką.

## Płytka z innym układem

Jeśli wybrano złą płytkę, **Kompilacja → Zmień płytkę** przenosi projekt na inną: NightExpress zmienia ustawienia kompilacji i pokazuje, które piny w kodzie trzeba sprawdzić.
