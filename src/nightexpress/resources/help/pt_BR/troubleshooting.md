# Quando algo não funciona

## Compilação

| O que você vê | O que fazer |
|---|---|
| A primeira compilação "trava" por muito tempo | O rustup baixa o toolchain e o cargo as bibliotecas. Leva alguns minutos, só na primeira vez. |
| "cargo não encontrado" | Instale o Rust de rustup.rs e reinicie o NightExpress. **Ajuda → Verificar as ferramentas do Rust** mostra o que falta. |
| Erros no código | A aba **Problemas**: um clique abre a linha. F8 / <kbd>Shift+F8</kbd> vão para o próximo / anterior. |
| O programa não cabe na flash | Mude o perfil para **release** (código menor) ou remova o que não é necessário. O painel Alvo mostra quanto está ocupado. |

## Gravação

| O que você vê | O que fazer |
|---|---|
<!-- only: windows -->
| ST-Link não encontrado | O cabo, a porta USB, o driver no Windows. Veja [ST-Link](help:stlink). |
<!-- end -->
<!-- only: mac, linux -->
| ST-Link não encontrado | O cabo, a porta USB. Veja [ST-Link](help:stlink). |
<!-- end -->
| O ST-Link está ocupado | Feche o STM32CubeIDE, o CubeProgrammer, o OpenOCD, outro probe-rs. |
| O chip não responde | Os fios SWDIO/SWCLK/GND, a alimentação, **BOOT0 = 0**. Se o programa desligou o SWD, grave segurando Reset. |
| Há outro chip conectado | A placa escolhida está errada: compare a marcação do chip. Veja [Como escolher a placa](help:boards). |
| O bootloader UART não responde | Troque TX e RX, verifique BOOT0 = 1 durante o Reset. Veja [USB-TTL](help:usb_ttl). |
<!-- only: windows -->
| O dispositivo DFU não aparece | BOOT0 + Reset de novo, outro cabo; no Windows o driver WinUSB. Veja [USB DFU](help:usb_dfu). |
<!-- end -->
<!-- only: mac, linux -->
| O dispositivo DFU não aparece | BOOT0 + Reset de novo, outro cabo. Veja [USB DFU](help:usb_dfu). |
<!-- end -->

## Depois da gravação

| O que você vê | O que fazer |
|---|---|
| O LED não pisca | Verifique o pino do LED em `src/main.rs`; na Blue Pill coloque BOOT0 de volta em 0 e pressione Reset. |
| A aba RTT está vazia | O programa precisa usar `defmt-rtt` (o exemplo RTT Hello) e ser gravado por um ST-Link. |
| Lixo no monitor UART | A velocidade errada: coloque a do código (normalmente 115200). |
| Um módulo não responde | Alimentação de 3,3 V, SCL/SDA não trocados, o endereço do módulo. Veja [Módulos](help:modules). |

## Depuração

| O que você vê | O que fazer |
|---|---|
| Um ponto de parada está cinza ou em outra linha | Essa linha não tem código depois da otimização: o ponto vai para a próxima. Veja [Depuração](help:debugging). |
| Variáveis "optimized out" | Mude o perfil para **dev**. |
