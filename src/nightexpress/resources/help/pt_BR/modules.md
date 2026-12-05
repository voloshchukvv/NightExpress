# Módulos: sensores, telas e LEDs

**Compilação → Adicionar módulo** adiciona um módulo ao projeto com um clique: copia o driver para `src/`, adiciona as bibliotecas necessárias e coloca o código de configuração e leitura no `main.rs`. A janela mostra quais fios vão para onde. Quaisquer módulos podem conviver no mesmo projeto.

## Sensores em I2C

| Módulo | O que mede | Endereço |
|---|---|---|
| **MPU-6050** (GY-521) | aceleração, rotação | 0x68 |
| **BMP180** | pressão, temperatura | 0x77 |
| **BMP280 / BME280** | pressão, temperatura; o BME280 também umidade | 0x76 ou 0x77 |
| **AHT20 / AHT21 / AHT10** | temperatura, umidade | 0x38 |
| **SHT30 / SHT31 / SHT35** | temperatura, umidade (com precisão) | 0x44 ou 0x45 |
| **DS3231** (ZS-042) | data e hora, mantidas por uma bateria | 0x68 |
| **BH1750** (GY-302) | luz, em lux | 0x23 ou 0x5C |
| **INA219** | corrente, tensão, potência | 0x40 |
| **QMC5883L / HMC5883L** (GY-271) | campo magnético, rumo | 0x0D / 0x1E |

| Módulo | Placa |
|---|---|
| VCC (VIN) | 3.3V |
| GND | GND |
| SCL | o SCL da placa (PB6 na Blue Pill) |
| SDA | o SDA da placa (PB7 na Blue Pill) |

- Vários módulos I2C compartilham os mesmos dois fios: o segundo e os seguintes entram no barramento.
- Esses módulos já têm os resistores de pull-up em SCL/SDA.
- Os pinos podem ser escolhidos na janela: só os que o chip realmente suporta para I2C.
- Os valores aparecem na aba [RTT](help:logs).
- Dois módulos no mesmo endereço não podem dividir um barramento: o **DS3231** e o **MPU-6050** ficam ambos em 0x68 (ligue o pino AD0 do MPU em 3.3V e ele vai para 0x69), o **BMP180** e um BMP280 com SDO em nível alto ambos em 0x77. Ou ponha um deles em outro barramento I2C.
- **BME280**: o mesmo módulo do BMP280, mas o chip se apresenta como "BME" e a leitura traz a umidade. Muitas placas vendidas como BME280 têm um BMP280: aí não há umidade.
- **AHT10**: ele não envia checksum; adicione `aht.set_check_crc(false)` depois da configuração.
- **DS3231**: na primeira vez (ou com a bateria fraca) o relógio está parado, e o código inserido o acerta para a hora escrita nele. Ponha ali a hora atual, grave e depois remova esse `rtc.set(…)`. O ZS-042 carrega a bateria por um diodo e um resistor: com uma CR2032 comum (não recarregável), retire esse resistor (200 Ω, marcado "201") ou o diodo.
- **INA219**: a corrente medida passa pelo módulo de VIN+ para VIN−, em série com a carga; a tensão do barramento é a de VIN−, até 26 V. Com o shunt usual de 0,1 Ω, mede até ±3,2 A.
- **Bússola**: a maioria dos GY-271 vendidos hoje tem um QMC5883L, mesmo com a etiqueta HMC5883L; o driver encontra qualquer um. O rumo segue a seta X do módulo, a partir do norte magnético: mantenha o módulo na horizontal e longe de ímãs, motores e ferro. No GY-87 a bússola fica atrás do MPU-6050; a configuração do MPU-6050 abre o caminho até ela, então adicione o MPU-6050 também.

## Telas em I2C

**OLED SSD1306 / SH1106** (0,96" e 0,91" com SSD1306, 1,3" com SH1106) e **LCD1602 / LCD2004** com adaptador I2C (PCF8574): ligados como os sensores acima, até no mesmo barramento.

- OLED: desenhar muda a imagem na memória, e `oled.flush()` a envia para a tela (cerca de 0,1 s a 100 kHz): desenhe tudo primeiro, depois um `flush`. As de 1,3" precisam de `ssd1306::Panel::Sh1106_128x64` na configuração (com o errado a imagem fica deslocada e aparece uma faixa de ruído numa borda), as de 0,91" de `Ssd1306_128x32`.
- LCD: VCC vai em **5V**: a 3,3 V as letras ficam claras demais para ver. O adaptador puxa SDA/SCL para 5 V; na maioria dos STM32 os pinos de I2C toleram 5 V (FT no datasheet), mas confira o seu. Sem letras, só retângulos ou nada: gire o parafuso azul de contraste atrás. Display 20×4: `lcd1602::Lcd::new(…, 20, 4)`. O adaptador fica em 0x27 ou 0x3F; outros: `Lcd::with_address`.

## Telas em SPI

Cada tela em SPI ocupa um barramento próprio: na Blue Pill uma no SPI1 (PA5/PA7), outra no SPI2 (PB13/PB15). As linhas de controle (CS, DC, RESET) podem ir para quaisquer pinos livres na janela. **Não use PA13 e PA14**: são o SWD, e o ST-Link perderia a placa (a janela não os oferece).

| Tela | Placa (Blue Pill / Black Pill) |
|---|---|
| VCC, LED / BLK | 3.3V |
| GND | GND |
| SCK (SCL, CLK) | PA5 |
| MOSI (SDI, SDA, DIN) | PA7 |
| CS (CE) | PA4 |
| DC (A0) | PB0 |
| RESET (RES, RST) | PB1 |

**ILI9341**: os módulos vermelhos de 2,2–3,2", 240×320.

- O painel de toque (pinos T_*) e o slot SD (SD_*) do módulo são chips separados; o driver não os usa.
- Tela branca sem imagem: quase sempre RESET, DC ou CS desligado. Cores invertidas: adicione `ili9341.set_inverted(true)` depois da configuração.

**ST7735**: os módulos vermelhos de 1,8", 128×160 (também 1,44" 128×128 e 0,96" 80×160).

- Os de 1,8" vêm em variantes, nomeadas pela cor da aba da película protetora. Vermelho e azul trocados: `st7735::Panel::RED_TAB` em vez de `BLACK_TAB`; faixa de ruído numa borda: `GREEN_TAB`. Os outros tamanhos: `SQUARE_128X128`, `IPS_80X160`.

**ST7789**: telas IPS de 1,3" / 1,54" 240×240 e também 240×320, 135×240, 172×320, 170×320, 240×280.

- Escolha o tamanho na configuração: `st7789::Panel::IPS_240X240` e afins. Com o errado a imagem fica cortada ou deslocada.
- Muitos módulos 240×240 não têm pino CS: deixe esse fio de fora; a configuração usa o modo SPI 3, de que eles precisam.
- Tela preta: RES ou DC, ou o tamanho do painel. Cores de negativo: `st7789.set_inverted(true)`.

**PCD8544 (Nokia 5110)**: a placa vermelha com a tela do Nokia 5110, 84×48, preto e branco. O pino LIGHT vai em GND (luz de fundo ligada; nas placas azuis, em 3.3V).

- Desenhar muda a imagem na memória, e `pcd8544.flush()` a envia para a tela: desenhe tudo primeiro, depois um `flush`.
- Tela vazia ou toda preta: quase sempre o contraste. Tente `pcd8544.set_contrast(…)` com um valor de 40 a 70. Se não ajudar, confira RST e CE.

**MAX7219**: matrizes de LED 8×8, uma ou uma cadeia (os módulos "4 em 1" FC-16, 32×8). VCC em **5V**, DIN, CS e CLK como acima; sem DC nem RESET.

- Quantas na cadeia: o número em `Max7219::<_, _, 4>`. A matriz junto ao DIN é a da direita.
- Texto espelhado ou girado: um módulo avulso com chip DIP precisa de `max7219::Layout::Generic`; de cabeça para baixo: `matrix.set_flipped(true)`.
- Brilho: `matrix.set_intensity(0..=15)`; uma cadeia no brilho máximo consome até um ampère.

## LEDs WS2812B

LEDs RGB endereçáveis: fitas, anéis, barras de 8. Usam um fio, DIN, no pino MOSI de um barramento SPI (PA7 na Blue Pill; a janela oferece todos os pinos MOSI); o SCK e os outros pinos de SPI ficam livres.

| LEDs | Placa |
|---|---|
| 5V | 5V |
| GND | GND |
| DIN | PA7 |

- DIN é a ponta de entrada: as setas da fita apontam para longe dela.
- Quantos: o número em `Ws2812::<_, 8>`. O brilho começa baixo (`leds.set_brightness(…)`, 0..=255): cada LED consome até 60 mA no branco total, então alimente fitas longas com uma fonte de 5 V própria, com o GND em comum com a placa.
- Os dados saem em 3,3 V, o que quase todo WS2812B a 5 V aceita. Se o primeiro LED piscar ou mostrar cores erradas, um conversor de nível (74AHCT125) no DIN resolve.

## Relógio DS1302

O pequeno módulo DS1302 com bateria CR2032 guarda a data e a hora com a placa desligada. Ele não tem I2C nem SPI: o driver controla as três linhas sozinho, então **quaisquer três pinos livres** servem. A janela oferece pinos de que nada mais na placa precisa, e cada um pode ser trocado. A hora aparece na aba [RTT](help:logs).

| Módulo | Placa (Blue Pill) |
|---|---|
| VCC | 3.3V |
| GND | GND |
| CLK | PA1 |
| DAT | PA2 |
| RST | PA3 |

- Na primeira vez (ou com a bateria fraca) o relógio está parado, e o código inserido acerta a hora escrita nele. Coloque ali a hora atual, grave e depois remova esse `ds1302.set(…)`.
- O DS1302 funciona com um cristal separado e pode adiantar ou atrasar alguns minutos por mês. O DS3231 em I2C é mais preciso.
- O driver não liga o carregamento da bateria: uma CR2032 comum não é recarregável.
- O chip tem ainda 31 bytes de memória que a bateria mantém: `ds1302.write_ram(0, …)` e `ds1302.read_ram(0)`.
- "DS1302 does not answer": confira os três fios e a alimentação. Hora que pula ou está errada quase sempre é o fio DAT mal encaixado.

## Medidor de distância HC-SR04

O medidor ultrassônico mede de 2 cm a 4 m: emite um som e espera o eco. Como o DS1302, ele usa **quaisquer dois pinos livres**, que a janela oferece sozinha. A distância em milímetros aparece na aba [RTT](help:logs).

| Módulo | Placa (Blue Pill) |
|---|---|
| VCC | 5V |
| TRIG | PA1 |
| ECHO | PA2 por um divisor |
| GND | GND |

- O HC-SR04 é alimentado com **5V**, e a saída ECHO também dá 5 V. Nem todo pino do STM32 aguenta isso, então use um divisor: um resistor de 1 kΩ do ECHO até o pino da placa e 2 kΩ desse pino até o GND. Ou use um HC-SR04P (RCWL-1601): ele funciona com 3.3V e dispensa o divisor.
- O driver mede o eco com o contador SysTick do núcleo: exato em qualquer clock e em qualquer placa. Se o seu programa configura o SysTick por conta própria, use outra forma de medir o tempo.
- Deixe pelo menos 60 ms entre as medições, senão o sensor ouve o eco da anterior. O laço do exemplo Blink leva 0,5 s.
- "nothing within 4 m": não há nada na frente, ou o objeto é macio (tecido) ou está inclinado e desvia o som.
- A velocidade do som depende da temperatura: `sonar.set_temperature(…)` em °C (20 °C por padrão). 10 °C de diferença dá menos de 2 % na distância.

## Leitor RFID RC522

A placa azul RC522 (MFRC522) lê cartões e chaveiros de 13,56 MHz: MIFARE Classic, Ultralight, NTAG, muitos bilhetes de transporte. Aproxime um cartão e o número (UID) e o tipo dele aparecem na aba [RTT](help:logs). O mesmo cartão aparece de novo depois de ser afastado e aproximado outra vez.

| RC522 | Placa (Blue Pill / Black Pill) |
|---|---|
| SDA (SS) | PA4 |
| SCK | PA5 |
| MOSI | PA7 |
| MISO | PA6 |
| IRQ | deixe livre |
| GND | GND |
| RST | PB1 |
| 3.3V | 3.3V |

- Alimente só com **3.3V**: a placa não tem regulador, e 5 V a queimam.
- Ao contrário das telas, o RC522 responde, então precisa também do fio **MISO**. A janela usa o MISO do mesmo barramento que SCK/MOSI (PA6 com PA5/PA7); ele não é escolhido à parte.
- "RC522 does not answer" quase sempre é o MISO ou a alimentação. Cartão não aparece: encoste-o bem no centro da antena; o leitor enxerga a 2–4 cm.
- Celulares e cartões de banco costumam mostrar um número diferente a cada vez: eles enviam um UID aleatório.
- O UID só identifica o cartão e é fácil de copiar. Serve para uma contagem ou uma fechadura de brinquedo, mas não protege nada importante.

## Alimentação

Alimente os módulos pelo **3.3V** da placa, exceto onde acima diz 5V (o LCD, o MAX7219, os WS2812B, o HC-SR04). A maioria dos módulos tem regulador próprio e aceita 5 V também, mas os níveis lógicos do STM32 são de 3,3 V.
