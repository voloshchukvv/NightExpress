# Primeiros passos

O NightExpress compila um programa em Rust para um microcontrolador STM32 e grava-o no chip. De uma pasta vazia até um programa rodando na placa são alguns minutos.

## 1. Crie um projeto

**Arquivo → Novo projeto** (<kbd>Ctrl+N</kbd>):

1. Dê um nome ao projeto e escolha uma pasta.
2. Encontre a sua placa. O jeito mais fácil é pela marcação no chip, por exemplo `STM32F103C8T6`. À direita aparece o que a placa tem: o clock do núcleo, a memória, flash externa e assim por diante (veja [Como escolher a placa](help:boards)).
3. Escolha um modelo: o "Blink" pisca o LED e é o melhor primeiro teste.

## 2. Conecte a placa

Há três jeitos de colocar o programa no chip. O melhor é um ST-Link:

| Jeito | O que é preciso | Quando |
|---|---|---|
| [ST-Link (SWD)](help:stlink) | um programador ST-Link (cerca de US$ 3–5) ou uma placa Nucleo | sempre que possível: o mais rápido, com verificação do chip, depuração e log RTT |
| [USB-TTL](help:usb_ttl) | um adaptador USB-UART (CH340, CP2102, FT232) | sem ST-Link, placa F1 ou F4 |
| [USB DFU](help:usb_dfu) | só um cabo USB | placas F4 com conector USB próprio (Black Pill e outras) |

Um dispositivo conectado aparece no menu **Escolher dispositivo** à direita da barra de ferramentas. Se houver só um, o NightExpress o escolhe sozinho. O painel **Alvo** à direita mostra quais fios vão para onde na sua placa.

## 3. Compile e grave

- **Compilar** (<kbd>Ctrl+B</kbd>) só compila: verifica se o código não tem erros.
- **Compilar e gravar** (<kbd>Ctrl+U</kbd>) compila e grava o chip. Depois a placa reinicia e roda o programa.

A primeira compilação pode levar alguns minutos: o Rust baixa as ferramentas e as bibliotecas. As seguintes levam segundos.

## 4. Próximos passos

- [Logs: RTT e UART](help:logs): ver o que o programa escreve.
- [Depuração](help:debugging): parar o programa numa linha e ver as variáveis.
- [Módulos](help:modules): adicionar um sensor ou uma tela com um item de menu.
- [Quando algo não funciona](help:troubleshooting).
