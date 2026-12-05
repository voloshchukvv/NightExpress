# USB DFU: o USB da placa

Os chips **STM32F4** têm um bootloader que funciona pelo próprio USB do chip (o modo **DFU**). Placas com esse chip e um conector USB são gravadas só com um cabo: sem ST-Link e sem adaptador.

## Quais placas

- **Black Pill** (STM32F401, STM32F411);
- **WeAct F405 / F412 / F446** (as placas core de 64 pinos);
- placas **STM32F407** e **STM32F429** com conector USB ligado a PA11/PA12.

Placas **STM32F1** (Blue Pill) não conseguem: o bootloader delas não tem DFU.

## Uma vez só

O NightExpress grava com a ferramenta **dfu-util**:

<!-- only: mac -->
- **macOS:** `brew install dfu-util`
<!-- end -->
<!-- only: linux -->
- **Linux:** `sudo apt install dfu-util` (ou o pacote da sua distribuição); para funcionar sem sudo, uma regra udev para `0483:df11`.
<!-- end -->
<!-- only: windows -->
- **Windows:** instale o dfu-util e o driver **WinUSB** para o dispositivo "STM32 BOOTLOADER" (o jeito mais fácil é a ferramenta Zadig).
<!-- end -->

Sem o dfu-util, o NightExpress diz como instalá-lo.

## Gravando

1. Conecte a placa com um cabo USB (um que transmita dados, não só energia).
2. Inicie o bootloader:
   - **segure BOOT0**;
   - pressione e solte **Reset (NRST)**;
   - **solte BOOT0**.
3. **STM32 BOOTLOADER** aparece no menu **Escolher dispositivo**: escolha-o.
4. **Compilar e gravar**. Depois da gravação, o programa inicia sozinho.

## Quando não funciona

- **O dispositivo não aparece**: repita o passo 2, segure BOOT0 por mais tempo, pressione Reset de novo. Algumas Black Pill não conseguem de primeira: é uma particularidade da placa, tente algumas vezes.
- Outro cabo ou porta USB (sem hub).
<!-- only: windows -->
- No Windows sem o driver WinUSB, o dfu-util não vê o dispositivo.
<!-- end -->
- Se o programa na placa estragou o USB ou os clocks, o bootloader inicia mesmo assim após BOOT0 + Reset: o DFU não depende do seu programa.
