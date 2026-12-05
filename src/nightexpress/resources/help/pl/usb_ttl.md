# USB-TTL i bootloader UART

Każdy STM32 ma wbudowany **bootloader**, który potrafi odebrać program przez UART. Dzięki temu płytkę można zaprogramować zwykłym adapterem USB-UART, bez ST-Linka.

Ten sposób jest wolniejszy i mniej wygodny: za każdym razem trzeba przełączać BOOT0, a [debugowanie](help:debugging) i [RTT](help:logs) wymagają ST-Linka. Ale jako zapasowe rozwiązanie ratuje sytuację.

## Adapter

Nada się każdy adapter USB-UART: **CH340**, **CP2102**, **FT232**, **PL2303**.

- Jeśli adapter ma przełącznik lub zworkę napięcia, ustaw **3.3V**. Wejścia PA9/PA10 większości STM32 tolerują 5 V, ale 3,3 V jest bezpieczniejsze.
<!-- only: windows -->
- Windows może wymagać sterownika układu adaptera (CH340 lub CP210x).
<!-- end -->

## Przewody

Przewody się **krzyżują**: nadajnik adaptera idzie do odbiornika układu i odwrotnie.

| Adapter | Płytka | Co to jest |
|---|---|---|
| TX | PA10 | RX układu (USART1) |
| RX | PA9 | TX układu (USART1) |
| GND | GND | wspólna masa |
| 3.3V | 3.3V | tylko jeśli płytka nie ma innego zasilania |

Gdy adapter jest wybrany, panel **Cel** po prawej pokazuje te piny dla Twojej płytki.

## Wgrywanie

1. Podłącz adapter i wybierz go w menu **Wybierz urządzenie**.
2. Naciśnij **Kompiluj i wgraj**. NightExpress poprosi o uruchomienie bootloadera:
   - **BOOT0 = 1**: na Blue Pill przestaw górną zworkę na 1; na Black Pill i płytkach WeAct przytrzymaj przycisk BOOT0;
   - naciśnij i puść **Reset**.
3. Po zapisie **ustaw z powrotem BOOT0 = 0** (zworka na miejsce albo puść przycisk) i naciśnij Reset: Twój program się uruchomi.

## Które płytki

- **STM32F1** (Blue Pill, Blue Pill Plus, Nucleo-F103RB) i **STM32F4** (Black Pill, WeAct F405/F412/F446, płytki F407/F429): tak, przez USART1 na PA9/PA10.
- **Małe płytki G030/G031/C011** (TSSOP20): nie, nie mają pinu BOOT0; wgrywaj [przez ST-Link](help:stlink).
- **Inne nowe płytki** (G0, G4, H5, H7, U5, WB): na razie w NightExpress tylko przez ST-Link.

## Gdy nie działa

- **Bootloader nie odpowiada**: najczęściej zamienione są TX i RX. Zamień je.
- Sprawdź, czy BOOT0 = 1 dokładnie **w chwili**, gdy naciskasz Reset. Zworka Blue Pill musi siedzieć pewnie.
- Odłącz wszystko inne od PA9/PA10 (wyświetlacz, moduł).
- Inny program (terminal, Arduino IDE) może trzymać port: zamknij go. NightExpress sam zwalnia własny monitor UART.
