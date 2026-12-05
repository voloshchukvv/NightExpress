# Modules: sensors, displays and LEDs

**Build → Add module** adds a module to the project in one click: it copies the driver to `src/`, adds the libraries it needs and puts the set-up and reading code into `main.rs`. The window shows which wires go where. Any modules can share one project.

## Sensors on I2C

| Module | What it measures | Address |
|---|---|---|
| **MPU-6050** (GY-521) | acceleration, rotation | 0x68 |
| **BMP180** | pressure, temperature | 0x77 |
| **BMP280 / BME280** | pressure, temperature; the BME280 humidity too | 0x76 or 0x77 |
| **AHT20 / AHT21 / AHT10** | temperature, humidity | 0x38 |
| **SHT30 / SHT31 / SHT35** | temperature, humidity (accurate) | 0x44 or 0x45 |
| **DS3231** (ZS-042) | date and time, kept by a coin cell | 0x68 |
| **BH1750** (GY-302) | light, in lux | 0x23 or 0x5C |
| **INA219** | current, voltage, power | 0x40 |
| **QMC5883L / HMC5883L** (GY-271) | magnetic field, heading | 0x0D / 0x1E |

| Module | Board |
|---|---|
| VCC (VIN) | 3.3V |
| GND | GND |
| SCL | the board's SCL (PB6 on the Blue Pill) |
| SDA | the board's SDA (PB7 on the Blue Pill) |

- Several I2C modules share the same two wires: the second and the next ones join the bus.
- These modules already have the pull-up resistors on SCL/SDA.
- The pins can be chosen in the window: only those the chip really supports for I2C.
- The values show up in the [RTT](help:logs) tab.
- Two modules at one address cannot share a bus: the **DS3231** and the **MPU-6050** are both at 0x68 (set the MPU's AD0 pin to 3.3V, then it is at 0x69), the **BMP180** and a BMP280 with SDO high both at 0x77. Or put one of them on another I2C bus.
- **BME280**: the same module as the BMP280, but the chip says "BME" and the reading has humidity. Many boards sold as BME280 carry a BMP280: then there is no humidity.
- **AHT10**: it sends no checksum; add `aht.set_check_crc(false)` after the set-up.
- **DS3231**: the first time (or with a flat coin cell) the clock is stopped; the inserted code then sets it to the time written in it. Put the time now there, flash, then remove that `rtc.set(…)`. The ZS-042 charges its coin cell through a diode and a resistor: with a non-rechargeable CR2032, remove that resistor (200 Ω, marked "201") or the diode.
- **INA219**: the measured current flows through the module from VIN+ to VIN−, in series with the load; the bus voltage is the one at VIN−, up to 26 V. With the usual 0.1 Ω shunt it measures up to ±3.2 A.
- **Compass**: most GY-271 sold now have a QMC5883L, even when labelled HMC5883L; the driver finds either. The heading is along the X arrow on the module, from magnetic north: keep the module flat and away from magnets, motors and iron. On a GY-87 the compass sits behind the MPU-6050; the MPU-6050's set-up opens the way to it, so add the MPU-6050 too.

## Displays on I2C

**SSD1306 / SH1106 OLED** (0.96" and 0.91" with an SSD1306, 1.3" with an SH1106) and **LCD1602 / LCD2004** with an I2C backpack (PCF8574): wired like the sensors above, on the same bus if you like.

- OLED: drawing changes the picture in memory, and `oled.flush()` sends it to the screen (about 0.1 s at 100 kHz): draw everything first, then one `flush`. The 1.3" ones need `ssd1306::Panel::Sh1106_128x64` in the set-up (with the wrong one the picture is shifted and a stripe of noise shows at an edge), the 0.91" ones `Ssd1306_128x32`.
- LCD: VCC goes to **5V**: at 3.3 V the letters are too pale to see. The backpack pulls SDA/SCL up to 5 V; on most STM32 the I2C pins are 5 V tolerant (FT in the datasheet), but check yours. No letters, only rectangles or nothing: turn the blue contrast screw on the back. A 20×4 display: `lcd1602::Lcd::new(…, 20, 4)`. The backpack is at 0x27 or 0x3F; others: `Lcd::with_address`.

## Displays on SPI

Each display on SPI takes its own bus: on a Blue Pill one on SPI1 (PA5/PA7), another on SPI2 (PB13/PB15). The control lines (CS, DC, RESET) can be moved to any free pins in the window. **Do not use PA13 and PA14**: they are SWD, and the ST-Link would lose the board (the window does not offer them).

| Display | Board (Blue Pill / Black Pill) |
|---|---|
| VCC, LED / BLK | 3.3V |
| GND | GND |
| SCK (SCL, CLK) | PA5 |
| MOSI (SDI, SDA, DIN) | PA7 |
| CS (CE) | PA4 |
| DC (A0) | PB0 |
| RESET (RES, RST) | PB1 |

**ILI9341**: the red 2.2–3.2" modules, 240×320.

- The touch panel (T_* pins) and the SD slot (SD_*) on the module are separate chips; the driver does not use them.
- A white screen without a picture: most often RESET, DC or CS is not connected. Inverted colours: add `ili9341.set_inverted(true)` after the set-up.

**ST7735**: the red 1.8" modules, 128×160 (also 1.44" 128×128 and 0.96" 80×160).

- The 1.8" ones come in variants, named after the tab colour of their protective film. Red and blue swapped: `st7735::Panel::RED_TAB` instead of `BLACK_TAB`; a stripe of noise along an edge: `GREEN_TAB`. The other sizes: `SQUARE_128X128`, `IPS_80X160`.

**ST7789**: IPS displays, 1.3" / 1.54" 240×240 and 240×320, 135×240, 172×320, 170×320, 240×280.

- Choose the size in the set-up: `st7789::Panel::IPS_240X240` and the like. With the wrong one the picture is cut off or shifted.
- Many 240×240 modules have no CS pin: leave that wire out; the set-up uses SPI mode 3, which they need.
- Black screen: RES or DC, or the panel size. Colours like a negative: `st7789.set_inverted(true)`.

**PCD8544 (Nokia 5110)**: the red board with the Nokia 5110 screen, 84×48, black and white. Its LIGHT pin goes to GND (the backlight on; on the blue boards to 3.3V).

- Drawing changes the picture in memory, and `pcd8544.flush()` sends it to the screen: draw everything first, then one `flush`.
- An empty or all-black screen: most often the contrast. Try `pcd8544.set_contrast(…)` with a value from 40 to 70. If that does not help, check RST and CE.

**MAX7219**: 8×8 LED matrices, one or a chain (the "4 in 1" FC-16 modules, 32×8). VCC to **5V**, DIN, CS and CLK as above; no DC or RESET.

- How many in the chain: the number in `Max7219::<_, _, 4>`. The matrix at DIN is the rightmost one.
- Text mirrored or turned: a single module with a DIP chip needs `max7219::Layout::Generic`; upside down: `matrix.set_flipped(true)`.
- Brightness: `matrix.set_intensity(0..=15)`; a chain at full brightness takes up to an ampere.

## WS2812B LEDs

Addressable RGB LEDs: strips, rings, the sticks of 8. They take one wire, DIN, to the MOSI pin of an SPI bus (PA7 on a Blue Pill; the window offers every MOSI pin); SCK and the other SPI pins stay free.

| LEDs | Board |
|---|---|
| 5V | 5V |
| GND | GND |
| DIN | PA7 |

- DIN is the input end: the arrows on the strip point away from it.
- How many: the number in `Ws2812::<_, 8>`. The brightness starts low (`leds.set_brightness(…)`, 0..=255): each LED takes up to 60 mA at full white, so feed long strips from their own 5 V supply, with GND shared with the board.
- The data comes at 3.3 V, which almost every WS2812B takes at 5 V. If the first LED flickers or shows wrong colours, a level shifter (74AHCT125) on DIN helps.

## DS1302 clock

The small DS1302 module with a CR2032 cell keeps the date and time while the board is off. It has no I2C or SPI: the driver works its three lines itself, so **any three free pins** will do. The dialog offers ones nothing else on the board needs, and each can be changed. The time appears in the [RTT](help:logs) tab.

| Module | Board (Blue Pill) |
|---|---|
| VCC | 3.3V |
| GND | GND |
| CLK | PA1 |
| DAT | PA2 |
| RST | PA3 |

- The first time (or with a flat cell) the clock is stopped, and the inserted code sets the time written in it. Put the time now there, flash, then remove that `ds1302.set(…)`.
- The DS1302 runs from a separate crystal and may gain or lose a few minutes a month. The DS3231 on I2C is more accurate.
- The driver does not switch the cell charger on: an ordinary CR2032 is not rechargeable.
- The chip also has 31 bytes of memory the cell keeps: `ds1302.write_ram(0, …)` and `ds1302.read_ram(0)`.
- "DS1302 does not answer": check the three wires and the power. A time that jumps or is wrong is most often a loose DAT wire.

## HC-SR04 rangefinder

The ultrasonic rangefinder measures from 2 cm to 4 m: it sends a sound and waits for the echo. Like the DS1302, it goes on **any two free pins**, which the dialog offers itself. The distance in millimetres appears in the [RTT](help:logs) tab.

| Module | Board (Blue Pill) |
|---|---|
| VCC | 5V |
| TRIG | PA1 |
| ECHO | PA2 through a divider |
| GND | GND |

- The HC-SR04 runs on **5V**, and its ECHO output gives 5 V as well. Not every STM32 pin takes that, so use a divider: a 1 kΩ resistor from ECHO to the board's pin and 2 kΩ from that pin to GND. Or take an HC-SR04P (RCWL-1601): it runs on 3.3V and needs no divider.
- The driver times the echo with the core's SysTick counter: exact at any clock and on any board. If your program sets SysTick up itself, use another way of timing.
- Leave at least 60 ms between measurements, or the sensor hears the echo of the last one. The Blink example's loop takes 0.5 s.
- "nothing within 4 m": nothing is in front, or the thing is soft (cloth) or slanted and sends the sound aside.
- The speed of sound depends on the temperature: `sonar.set_temperature(…)` in °C (20 °C by default). 10 °C off is under 2 % of the distance.

## RC522 RFID reader

The blue RC522 (MFRC522) board reads 13.56 MHz cards and key fobs: MIFARE Classic, Ultralight, NTAG, many transit passes. Bring a card to it and its number (UID) and type appear in the [RTT](help:logs) tab. The same card is shown again after it has been taken away and brought back.

| RC522 | Board (Blue Pill / Black Pill) |
|---|---|
| SDA (SS) | PA4 |
| SCK | PA5 |
| MOSI | PA7 |
| MISO | PA6 |
| IRQ | leave free |
| GND | GND |
| RST | PB1 |
| 3.3V | 3.3V |

- Power it from **3.3V** only: the board has no regulator, and 5 V burns it.
- Unlike the displays, the RC522 answers, so it needs a **MISO** wire too. The dialog takes the MISO of the same bus as SCK/MOSI (PA6 with PA5/PA7); it is not chosen separately.
- "RC522 does not answer" is most often MISO or the power. No card seen: hold it flat against the middle of the antenna; the reader sees 2–4 cm.
- A phone or a bank card often shows a different number each time: they send a random UID.
- The UID only identifies a card and is easy to copy. Fine for a tally or a toy lock, but no protection for anything that matters.

## Power

Power the modules from the board's **3.3V**, except where it says 5V above (the LCD, the MAX7219, the WS2812B, the HC-SR04). Most modules have their own regulator and take 5 V too, but the STM32's logic levels are 3.3 V.
