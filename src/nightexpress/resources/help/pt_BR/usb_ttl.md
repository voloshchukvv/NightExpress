# USB-TTL e o bootloader UART

Todo STM32 tem um **bootloader** interno que consegue receber um programa pela UART. Então uma placa pode ser gravada com um adaptador USB-UART comum, sem ST-Link.

Este jeito é mais lento e menos prático: é preciso mudar o BOOT0 toda vez, e a [depuração](help:debugging) e o [RTT](help:logs) precisam de um ST-Link. Mas como alternativa ele salva o dia.

## O adaptador

Qualquer adaptador USB-UART serve: **CH340**, **CP2102**, **FT232**, **PL2303**.

- Se o adaptador tem uma chave ou jumper de nível, coloque em **3.3V**. As entradas PA9/PA10 da maioria dos STM32 toleram 5 V, mas 3,3 V é mais seguro.
<!-- only: windows -->
- O Windows pode precisar do driver do chip do adaptador (CH340 ou CP210x).
<!-- end -->

## Os fios

Os fios **se cruzam**: o transmissor do adaptador vai para o receptor do chip, e vice-versa.

| Adaptador | Placa | O que é |
|---|---|---|
| TX | PA10 | o RX do chip (USART1) |
| RX | PA9 | o TX do chip (USART1) |
| GND | GND | terra em comum |
| 3.3V | 3.3V | só se a placa não tem outra alimentação |

O painel **Alvo** à direita mostra esses pinos para a sua placa quando um adaptador está escolhido.

## Gravando

1. Conecte o adaptador e escolha-o no menu **Escolher dispositivo**.
2. Pressione **Compilar e gravar**. O NightExpress pede para iniciar o bootloader:
   - **BOOT0 = 1**: na Blue Pill, mova o jumper de cima para 1; na Black Pill e nas placas WeAct, segure o botão BOOT0;
   - pressione e solte **Reset**.
3. Depois da gravação, **coloque BOOT0 de volta em 0** (o jumper de volta, ou solte o botão) e pressione Reset: o seu programa inicia.

## Quais placas

- **STM32F1** (Blue Pill, Blue Pill Plus, Nucleo-F103RB) e **STM32F4** (Black Pill, WeAct F405/F412/F446, placas F407/F429): sim, pela USART1 em PA9/PA10.
- **As placas pequenas G030/G031/C011** (TSSOP20): não, elas não têm pino BOOT0; grave-as [com um ST-Link](help:stlink).
- **Outras placas novas** (G0, G4, H5, H7, U5, WB): por enquanto, no NightExpress, só por ST-Link.

## Quando não funciona

- **O bootloader não responde**: na maioria das vezes TX e RX estão trocados. Troque-os.
- Verifique se BOOT0 = 1 exatamente **enquanto** o Reset é pressionado. O jumper da Blue Pill deve estar bem encaixado.
- Desconecte qualquer outra coisa de PA9/PA10 (uma tela, um módulo).
- Outro programa (um terminal, a Arduino IDE) pode manter a porta ocupada: feche-o. O NightExpress libera o próprio monitor UART sozinho.
