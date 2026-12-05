# Pierwsze kroki

NightExpress kompiluje program w Ruście dla mikrokontrolera STM32 i wgrywa go do układu. Droga od pustego folderu do programu działającego na płytce zajmuje kilka minut.

## 1. Utwórz projekt

**Plik → Nowy projekt** (<kbd>Ctrl+N</kbd>):

1. Nadaj projektowi nazwę i wybierz folder.
2. Znajdź swoją płytkę. Najłatwiej po oznaczeniu na układzie, np. `STM32F103C8T6`. Po prawej widać, co ma płytka: taktowanie rdzenia, pamięć, zewnętrzną pamięć flash itd. (zobacz [Wybór płytki](help:boards)).
3. Wybierz szablon: „Blink” miga diodą LED i jest najlepszym pierwszym sprawdzianem.

## 2. Podłącz płytkę

Program można wgrać do układu na trzy sposoby. Najlepszy jest ST-Link:

| Sposób | Czego potrzebujesz | Kiedy |
|---|---|---|
| [ST-Link (SWD)](help:stlink) | programatora ST-Link (ok. 15–25 zł) lub płytki Nucleo | zawsze, gdy się da: najszybciej, ze sprawdzeniem układu, debugowaniem i logiem RTT |
| [USB-TTL](help:usb_ttl) | adaptera USB-UART (CH340, CP2102, FT232) | brak ST-Linka, płytka F1 lub F4 |
| [USB DFU](help:usb_dfu) | tylko kabla USB | płytki F4 z własnym gniazdem USB (Black Pill i inne) |

Podłączone urządzenie pojawia się w menu **Wybierz urządzenie** po prawej stronie paska narzędzi. Gdy jest tylko jedno, NightExpress wybiera je sam. Panel **Cel** po prawej pokazuje, jak podłączyć przewody do Twojej płytki.

## 3. Kompiluj i wgraj

- **Kompiluj** (<kbd>Ctrl+B</kbd>) tylko kompiluje: sprawdza, czy kod nie ma błędów.
- **Kompiluj i wgraj** (<kbd>Ctrl+U</kbd>) kompiluje i zapisuje układ. Potem płytka się restartuje i uruchamia program.

Pierwsza kompilacja może potrwać kilka minut: Rust pobiera swoje narzędzia i biblioteki. Kolejne trwają sekundy.

## 4. Co dalej

- [Logi: RTT i UART](help:logs): zobacz, co wypisuje program.
- [Debugowanie](help:debugging): zatrzymaj program na wierszu i obejrzyj jego zmienne.
- [Moduły](help:modules): dodaj czujnik lub wyświetlacz jednym poleceniem z menu.
- [Gdy coś nie działa](help:troubleshooting).
