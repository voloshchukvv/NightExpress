# Como escolher a placa

## A marcação do chip

Tudo o que é preciso saber sobre o chip está escrito nele. Por exemplo, **STM32F103C8T6**:

| Parte | Significado |
|---|---|
| `STM32` | a família de microcontroladores da ST |
| `F1` | a série: F1, F4 são os clássicos; G0, C0 simples e baratos; G4 para controle de motores; H5, H7 os mais rápidos; U5 de baixo consumo; WB, WBA com Bluetooth |
| `03` | a linha dentro da série |
| `C` | o número de pinos: F 20, K 32, C 48, R 64, V 100, Z 144, I 176 |
| `8` | o tamanho da flash: 6 32 KB, 8 64 KB, B 128 KB, C 256 KB, E 512 KB, G 1 MB, I 2 MB |
| `T6` | o encapsulamento e a faixa de temperatura: não importam para o programa |

No assistente de novo projeto basta digitar a marcação do chip: a placa é encontrada.

## O cartão da placa

À direita da lista de placas aparecem:

- **O núcleo e o clock**, por exemplo Cortex-M7 até 480 MHz. Após iniciar, o programa roda no oscilador interno, mais devagar, até você configurar o clock.
- **Flash (ROM)**: quanto espaço há para o programa.
- **RAM**: a memória para variáveis e a pilha.
- **O que há na placa**: flash externa, tela, slot microSD, conector USB, cristal, ST-Link na placa.

## "A placa ainda não foi verificada em hardware"

Essas placas são descritas a partir da documentação e de fotos, mas ainda não foram testadas numa placa real. Na maioria das vezes tudo funciona. Se não, verifique o pino do LED em `src/main.rs`: ele pode estar errado.

## "Há outro chip conectado"

Ao gravar por um ST-Link, o NightExpress verifica o ID do chip. Se ele não corresponde à placa do projeto, a gravação é cancelada: compare a marcação do chip com a placa escolhida.

## Uma placa com outro chip

Se você escolheu a placa errada, **Compilação → Trocar placa** transfere o projeto para outra: o NightExpress muda as configurações de compilação e mostra quais pinos no código verificar.
