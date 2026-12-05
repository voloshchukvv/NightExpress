# Debugowanie

Debugowanie zatrzymuje program na wybranym wierszu, aby można było zobaczyć, co się dzieje: gdzie jest program, co zawierają zmienne, i iść dalej krok po kroku. Działa tylko przez [ST-Link](help:stlink).

## Start

1. Kliknij na lewo od numeru wiersza w edytorze (lub naciśnij **F9** w wierszu z kursorem): pojawi się czerwona kropka, czyli **punkt przerwania**.
2. Naciśnij **F5** albo przycisk z robakiem na pasku narzędzi.
3. NightExpress kompiluje program, sprawdza układ, wgrywa program i go uruchamia. Program zatrzymuje się w pierwszym punkcie przerwania; bez punktów przerwania — na początku `main`.

## Po zatrzymaniu

- Edytor podświetla wiersz, który **zaraz się wykona**.
- Karta **Debugowanie** na dole: po lewej **stos wywołań** (która funkcja wywołała którą), po prawej **zmienne**: lokalne (Variables), rejestry rdzenia (Registers) i globalne (Static). Zmienne z polami można rozwinąć.
- Wyjście [RTT](help:logs) jest widoczne także podczas debugowania.

## Klawisze

| Klawisz | Działanie |
|---|---|
| F5 | kontynuuj do następnego punktu przerwania |
| F6 | wstrzymaj: zatrzymaj program tam, gdzie jest |
| F10 | krok nad wierszem (funkcje w nim wykonają się w całości) |
| F11 | krok do wnętrza funkcji |
| <kbd>Shift+F11</kbd> | krok na zewnątrz bieżącej funkcji |
| <kbd>Shift+F5</kbd> | zatrzymaj debugowanie: program dalej działa na płytce |

Te same przyciski zastępują na pasku narzędzi „Kompiluj” i „Kompiluj i wgraj”.

## Warto wiedzieć

- **Punkt przerwania „przeskakuje” na inny wiersz.** Kompilator optymalizuje kod i nie na każdym wierszu da się zatrzymać. Punkt przerwania przechodzi wtedy na następny wiersz, na którym się da.
- **„optimized out”.** Po optymalizacji część zmiennych żyje tylko w rejestrach albo znika. W profilu **dev** jest ich mniej niż w **release**.
- **Krok nad długim opóźnieniem** (`cortex_m::asm::delay`) może trwać długo: probe-rs zatrzymuje wtedy rdzeń siłą i informuje o tym w logu.
- Punkty przerwania są zapisywane z projektem i przesuwają się razem z kodem, gdy dodajesz wiersze nad nimi.
- Podczas debugowania ST-Link jest zajęty: „Kompiluj i wgraj” najpierw kończy sesję.
