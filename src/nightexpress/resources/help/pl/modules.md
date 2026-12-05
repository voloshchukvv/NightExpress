# Moduły: czujniki, wyświetlacze i diody LED

**Kompilacja → Dodaj moduł** dodaje moduł do projektu jednym kliknięciem: kopiuje sterownik do `src/`, dodaje potrzebne biblioteki i wstawia kod konfiguracji i odczytu do `main.rs`. Okno pokazuje, jak podłączyć przewody. W jednym projekcie mogą być dowolne moduły naraz.

## Czujniki na I2C

| Moduł | Co mierzy | Adres |
|---|---|---|
| **MPU-6050** (GY-521) | przyspieszenie, obrót | 0x68 |
| **BMP180** | ciśnienie, temperatura | 0x77 |
| **BMP280 / BME280** | ciśnienie, temperatura; BME280 także wilgotność | 0x76 lub 0x77 |
| **AHT20 / AHT21 / AHT10** | temperatura, wilgotność | 0x38 |
| **SHT30 / SHT31 / SHT35** | temperatura, wilgotność (dokładnie) | 0x44 lub 0x45 |
| **DS3231** (ZS-042) | data i godzina, podtrzymywane baterią | 0x68 |
| **BH1750** (GY-302) | natężenie światła w luksach | 0x23 lub 0x5C |
| **INA219** | prąd, napięcie, moc | 0x40 |
| **QMC5883L / HMC5883L** (GY-271) | pole magnetyczne, kierunek | 0x0D / 0x1E |

| Moduł | Płytka |
|---|---|
| VCC (VIN) | 3.3V |
| GND | GND |
| SCL | SCL płytki (PB6 na Blue Pill) |
| SDA | SDA płytki (PB7 na Blue Pill) |

- Kilka modułów I2C dzieli te same dwa przewody: drugi i kolejne dołączają do magistrali.
- Te moduły mają już rezystory podciągające na SCL/SDA.
- Piny można wybrać w oknie: tylko te, które układ naprawdę obsługuje dla I2C.
- Wartości pojawiają się na karcie [RTT](help:logs).
- Dwa moduły o tym samym adresie nie mogą dzielić magistrali: **DS3231** i **MPU-6050** są oba pod 0x68 (podaj 3.3V na pin AD0 MPU, wtedy jest pod 0x69), **BMP180** i BMP280 z SDO w stanie wysokim oba pod 0x77. Albo podłącz jeden z nich do innej magistrali I2C.
- **BME280**: ten sam moduł co BMP280, ale układ przedstawia się jako „BME”, a odczyt zawiera wilgotność. Wiele płytek sprzedawanych jako BME280 ma BMP280: wtedy wilgotności nie ma.
- **AHT10** nie wysyła sumy kontrolnej: po konfiguracji dodaj `aht.set_check_crc(false)`.
- **DS3231**: za pierwszym razem (albo z rozładowaną baterią) zegar stoi, a wstawiony kod ustawia go na zapisaną w nim godzinę. Wpisz tam aktualny czas, wgraj, potem usuń to `rtc.set(…)`. ZS-042 ładuje baterię przez diodę i rezystor: ze zwykłą (nie akumulatorową) CR2032 wylutuj ten rezystor (200 Ω, oznaczenie „201”) albo diodę.
- **INA219**: mierzony prąd płynie przez moduł od VIN+ do VIN−, szeregowo z obciążeniem; napięcie magistrali to napięcie na VIN−, do 26 V. Ze zwykłym bocznikiem 0,1 Ω mierzy do ±3,2 A.
- **Kompas**: większość sprzedawanych dziś GY-271 ma QMC5883L, nawet z napisem HMC5883L; sterownik znajdzie każdy z nich. Kierunek wskazuje strzałka X na module, od północy magnetycznej: trzymaj moduł poziomo, z dala od magnesów, silników i żelaza. Na GY-87 kompas jest za MPU-6050; konfiguracja MPU-6050 otwiera do niego drogę, więc dodaj też MPU-6050.

## Wyświetlacze na I2C

**OLED SSD1306 / SH1106** (0,96" i 0,91" z SSD1306, 1,3" z SH1106) i **LCD1602 / LCD2004** z konwerterem I2C (PCF8574): podłączane jak czujniki powyżej, choćby na tę samą magistralę.

- OLED: rysowanie zmienia obraz w pamięci, a `oled.flush()` wysyła go na ekran (ok. 0,1 s przy 100 kHz): najpierw narysuj wszystko, potem jeden `flush`. Moduły 1,3" potrzebują w konfiguracji `ssd1306::Panel::Sh1106_128x64` (z niewłaściwym obraz jest przesunięty, a przy krawędzi widać pasek szumu), moduły 0,91" — `Ssd1306_128x32`.
- LCD: VCC na **5V**: przy 3,3 V litery są zbyt blade. Konwerter podciąga SDA/SCL do 5 V; w większości STM32 piny I2C znoszą 5 V (FT w nocie katalogowej), ale sprawdź swój układ. Brak liter, tylko prostokąty albo nic: pokręć niebieskim potencjometrem kontrastu z tyłu. Wyświetlacz 20×4: `lcd1602::Lcd::new(…, 20, 4)`. Konwerter jest pod 0x27 albo 0x3F; inne adresy: `Lcd::with_address`.

## Wyświetlacze na SPI

Każdy wyświetlacz na SPI zajmuje własną magistralę: na Blue Pill jeden na SPI1 (PA5/PA7), drugi na SPI2 (PB13/PB15). Linie sterujące (CS, DC, RESET) można w oknie przenieść na dowolne wolne piny. **Nie używaj PA13 i PA14**: to SWD i ST-Link straciłby płytkę (okno ich nie proponuje).

| Wyświetlacz | Płytka (Blue Pill / Black Pill) |
|---|---|
| VCC, LED / BLK | 3.3V |
| GND | GND |
| SCK (SCL, CLK) | PA5 |
| MOSI (SDI, SDA, DIN) | PA7 |
| CS (CE) | PA4 |
| DC (A0) | PB0 |
| RESET (RES, RST) | PB1 |

**ILI9341**: czerwone moduły 2,2–3,2", 240×320.

- Panel dotykowy (piny T_*) i gniazdo SD (SD_*) na module to osobne układy; sterownik ich nie używa.
- Biały ekran bez obrazu: najczęściej niepodłączony RESET, DC lub CS. Odwrócone kolory: dodaj `ili9341.set_inverted(true)` po konfiguracji.

**ST7735**: czerwone moduły 1,8", 128×160 (także 1,44" 128×128 i 0,96" 80×160).

- Moduły 1,8" występują w odmianach nazywanych od koloru języczka folii ochronnej. Czerwony i niebieski zamienione: `st7735::Panel::RED_TAB` zamiast `BLACK_TAB`; pasek szumu przy krawędzi: `GREEN_TAB`. Inne rozmiary: `SQUARE_128X128`, `IPS_80X160`.

**ST7789**: wyświetlacze IPS 1,3" / 1,54" 240×240 oraz 240×320, 135×240, 172×320, 170×320, 240×280.

- Rozmiar wybierz w konfiguracji: `st7789::Panel::IPS_240X240` itp. Z niewłaściwym obraz jest ucięty lub przesunięty.
- Wiele modułów 240×240 nie ma pinu CS: ten przewód pomiń; konfiguracja używa trybu SPI 3, którego potrzebują.
- Czarny ekran: RES lub DC albo rozmiar panelu. Kolory jak na negatywie: `st7789.set_inverted(true)`.

**PCD8544 (Nokia 5110)**: czerwona płytka z ekranem z Nokii 5110, 84×48, czarno-biały. Jego pin LIGHT idzie do GND (podświetlenie włączone; na niebieskich płytkach do 3.3V).

- Rysowanie zmienia obraz w pamięci, a `pcd8544.flush()` wysyła go na ekran: najpierw narysuj wszystko, potem jeden `flush`.
- Pusty lub całkiem czarny ekran: najczęściej kontrast. Spróbuj `pcd8544.set_contrast(…)` z wartością od 40 do 70. Jeśli nie pomaga, sprawdź RST i CE.

**MAX7219**: matryce LED 8×8, jedna lub łańcuch (moduły „4 w 1” FC-16, 32×8). VCC na **5V**, DIN, CS i CLK jak wyżej; bez DC i RESET.

- Ile matryc w łańcuchu: liczba w `Max7219::<_, _, 4>`. Matryca przy DIN jest skrajna z prawej.
- Tekst odbity lub obrócony: pojedynczy moduł z układem w obudowie DIP potrzebuje `max7219::Layout::Generic`; do góry nogami: `matrix.set_flipped(true)`.
- Jasność: `matrix.set_intensity(0..=15)`; łańcuch przy pełnej jasności pobiera do ampera.

## Diody WS2812B

Adresowalne diody RGB: taśmy, pierścienie, listwy po 8. Potrzebują jednego przewodu, DIN, do pinu MOSI magistrali SPI (PA7 na Blue Pill; okno proponuje każdy pin MOSI); SCK i pozostałe piny SPI zostają wolne.

| Diody | Płytka |
|---|---|
| 5V | 5V |
| GND | GND |
| DIN | PA7 |

- DIN to koniec wejściowy: strzałki na taśmie wskazują od niego.
- Ile diod: liczba w `Ws2812::<_, 8>`. Jasność na początku jest niska (`leds.set_brightness(…)`, 0..=255): każda dioda pobiera do 60 mA przy pełnej bieli, więc długie taśmy zasilaj z osobnego zasilacza 5 V, z GND wspólnym z płytką.
- Dane mają poziom 3,3 V, który rozumie prawie każda WS2812B przy 5 V. Jeśli pierwsza dioda migocze lub pokazuje złe kolory, pomoże konwerter poziomów (74AHCT125) na DIN.

## Zegar DS1302

Mały moduł DS1302 z baterią CR2032 trzyma datę i godzinę, gdy płytka jest wyłączona. Nie ma I2C ani SPI: sterownik sam przełącza trzy linie, więc nadadzą się **dowolne trzy wolne wyprowadzenia**. Okno proponuje te, których nic innego na płytce nie potrzebuje, i każde można zmienić. Czas pojawia się na karcie [RTT](help:logs).

| Moduł | Płytka (Blue Pill) |
|---|---|
| VCC | 3.3V |
| GND | GND |
| CLK | PA1 |
| DAT | PA2 |
| RST | PA3 |

- Za pierwszym razem (albo z rozładowaną baterią) zegar stoi, a wstawiony kod ustawia zapisany w nim czas. Wpisz tam bieżący czas, wgraj, a potem usuń to `ds1302.set(…)`.
- DS1302 chodzi na osobnym kwarcu i może spieszyć się lub spóźniać o kilka minut w miesiącu. Dokładniejszy jest DS3231 na I2C.
- Sterownik nie włącza ładowania baterii: zwykła CR2032 to nie akumulator.
- Układ ma też 31 bajtów pamięci, którą trzyma bateria: `ds1302.write_ram(0, …)` i `ds1302.read_ram(0)`.
- „DS1302 does not answer” — sprawdź trzy przewody i zasilanie. Czas skacze albo jest zły — najczęściej luźny przewód DAT.

## Dalmierz HC-SR04

Ultradźwiękowy dalmierz mierzy od 2 cm do 4 m: wysyła dźwięk i czeka na echo. Tak jak DS1302 podłącza się do **dowolnych dwóch wolnych wyprowadzeń**, które okno proponuje samo. Odległość w milimetrach pojawia się na karcie [RTT](help:logs).

| Moduł | Płytka (Blue Pill) |
|---|---|
| VCC | 5V |
| TRIG | PA1 |
| ECHO | PA2 przez dzielnik |
| GND | GND |

- HC-SR04 zasila się z **5V**, a jego wyjście ECHO też daje 5 V. Nie każde wyprowadzenie STM32 to wytrzyma, więc użyj dzielnika: rezystor 1 kΩ od ECHO do wyprowadzenia płytki i 2 kΩ od tego wyprowadzenia do GND. Albo weź HC-SR04P (RCWL-1601): działa z 3.3V i nie potrzebuje dzielnika.
- Sterownik mierzy echo licznikiem SysTick rdzenia: dokładnie przy każdym taktowaniu i na każdej płytce. Jeśli Twój program sam konfiguruje SysTick, użyj innego sposobu mierzenia czasu.
- Między pomiarami musi minąć co najmniej 60 ms, inaczej czujnik słyszy echo poprzedniego. Pętla przykładu Blink trwa 0,5 s.
- „nothing within 4 m” — przed czujnikiem nic nie ma albo przedmiot jest miękki (tkanina) lub ustawiony ukośnie i odbija dźwięk w bok.
- Prędkość dźwięku zależy od temperatury: `sonar.set_temperature(…)` w °C (domyślnie 20 °C). 10 °C różnicy to mniej niż 2 % odległości.

## Czytnik RFID RC522

Niebieska płytka RC522 (MFRC522) czyta karty i breloki 13,56 MHz: MIFARE Classic, Ultralight, NTAG, wiele biletów komunikacji. Zbliż kartę — w karcie [RTT](help:logs) pojawią się jej numer (UID) i typ. Tę samą kartę czytnik pokaże znowu, gdy zostanie zabrana i zbliżona ponownie.

| RC522 | Płytka (Blue Pill / Black Pill) |
|---|---|
| SDA (SS) | PA4 |
| SCK | PA5 |
| MOSI | PA7 |
| MISO | PA6 |
| IRQ | nie podłączaj |
| GND | GND |
| RST | PB1 |
| 3.3V | 3.3V |

- Zasilanie tylko **3.3V**: płytka nie ma stabilizatora, a 5 V ją spali.
- W odróżnieniu od wyświetlaczy RC522 odpowiada, więc potrzebuje też przewodu **MISO**. Okno bierze MISO tej samej magistrali co SCK/MOSI (PA6 do PA5/PA7); nie wybiera się go osobno.
- „RC522 does not answer” to najczęściej MISO albo zasilanie. Karta niewidoczna — przyłóż ją płasko na środek anteny: czytnik widzi na 2–4 cm.
- Telefon i karta płatnicza często pokazują za każdym razem inny numer: wysyłają losowy UID.
- UID tylko identyfikuje kartę i łatwo go skopiować. Wystarczy do ewidencji czy zabawkowego zamka, ale nie chroni niczego ważnego.

## Zasilanie

Zasilaj moduły z **3.3V** płytki, z wyjątkiem tych, przy których wyżej podano 5V (LCD, MAX7219, WS2812B, HC-SR04). Większość modułów ma własny stabilizator i przyjmuje też 5 V, ale poziomy logiczne STM32 to 3,3 V.
