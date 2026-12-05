# ST-Link (SWD)

O ST-Link é o programador e depurador da ST. Ele fala com o chip por **SWD**: dois fios de sinal mais o terra. É o jeito principal de trabalhar com o NightExpress: gravação com verificação do chip, [depuração](help:debugging) e o [log RTT](help:logs) só funcionam por ele.

## Tipos de ST-Link

- **ST-Link V2 "pen drive"**: um programador barato num invólucro de metal. Os nomes dos pinos estão impressos no invólucro e a ordem muda de lote para lote, então **sempre leia a etiqueta do invólucro**, não um diagrama da internet.
- **ST-Link V2 / V3 da ST**: os programadores originais, com conector de 20 pinos.
- **Placa Nucleo**: o ST-Link já vem na parte de cima da placa.

## Os fios

| ST-Link | Placa | Pino do chip |
|---|---|---|
| SWDIO | DIO / IO / SWDIO | PA13 |
| SWCLK | CLK / SWCLK | PA14 |
| GND | GND / G | — |
| 3.3V | 3V3 / 3.3 | — (alimentação, veja abaixo) |

A maioria das placas tem um conector separado de 4 pinos para eles numa borda:

- **Blue Pill**: o conector na ponta da placa, `3.3 IO CLK GND` (ou `3V3 DIO DCLK GND`).
- **Black Pill e placas WeAct**: um conector `3V3 DIO CLK GND` (invertido em algumas: `GND CLK DIO 3V3`). A ordem está sempre impressa na placa.
- **Placas com barras de pinos longas (F407, H743 core e outras)**: procure PA13 e PA14 ou um conector SWD separado (muitas vezes um 2×10 "JTAG" ou um de 4 pinos).
- **Nucleo**: não há nada para ligar: conecte a placa ao USB pelo conector de cima. Os jumpers **CN2** devem estar colocados (como vêm de fábrica).

O fio **RST** (NRST) é opcional. Ele ajuda quando o programa desligou o SWD (veja abaixo).

## Alimentação

- Se a placa **não** tem outra alimentação, o ST-Link a alimenta pelo **3.3V**.
- Se a placa já é alimentada pelo próprio USB ou por uma fonte, ligue só **SWDIO, SWCLK e GND**. Duas fontes de 3,3 V juntas não são uma boa ideia.
- **Nunca** ligue o **5V** do ST-Link num pino de 3,3 V.

## O jumper BOOT0

Para o ST-Link, **BOOT0 deve ser 0** (na Blue Pill: o jumper de cima em 0). Em 1, o chip inicia o bootloader interno após um reset, em vez do seu programa.

## Gravando

1. Conecte o ST-Link ao computador e à placa.
2. Escolha-o no menu **Escolher dispositivo**: ele se chama "ST-Link".
3. **Compilar e gravar**. O NightExpress primeiro verifica se a placa tem o chip para o qual o projeto foi compilado, depois grava e verifica o programa.

## Quando não funciona

- **"ST-Link não encontrado"**: outro cabo ou porta USB.
<!-- only: windows -->
  O Windows pode precisar do driver do ST-Link (STSW-LINK009).
<!-- end -->
<!-- only: linux -->
  O Linux precisa das regras udev do probe-rs.
<!-- end -->
- **"O ST-Link está ocupado"**: feche o STM32CubeIDE, o STM32CubeProgrammer, o OpenOCD ou outro probe-rs.
- **"O chip não responde"**: verifique os fios (SWDIO e SWCLK costumam ser trocados), a alimentação e BOOT0 = 0.
- **O programa desligou o SWD** (usou PA13/PA14 para outra coisa, ou dorme): segure o botão Reset da placa, pressione "Compilar e gravar" e solte o Reset um segundo depois. Ou ligue o RST do ST-Link ao NRST da placa.
- **Um ST-Link V2 "pen drive" não funciona com chips novos**: atualize o firmware dele com a ferramenta da ST (ST-LinkUpgrade).
- **Há outro chip conectado**: o projeto tem a placa errada. Veja [Como escolher a placa](help:boards).
