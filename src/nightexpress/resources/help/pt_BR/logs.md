# Logs: RTT e UART

Há dois jeitos de ver o que o programa escreve.

## RTT: pelo ST-Link, sem fios extras

Com o **RTT** (Real-Time Transfer) o programa escreve as mensagens num buffer na própria memória, e o [ST-Link](help:stlink) as lê pelos mesmos fios SWD. Sem adaptador e sem pinos extras.

1. Crie um projeto a partir do exemplo **RTT Hello**: ele já usa `defmt` e `defmt-rtt`. Ou adicione um [módulo](help:modules) ao projeto: ele os adiciona sozinho.
2. Escreva no código:

   ```rust
   defmt::info!("temperatura: {}", t);
   defmt::warn!("pressão fora da faixa");
   ```

3. **Compilar e gravar** pelo ST-Link: a aba **RTT** abre sozinha e mostra as mensagens.

As mensagens `defmt` são compactadas: ocupam pouco espaço e tempo na placa, e o probe-rs as decodifica no computador.

## O monitor UART: por um adaptador USB-UART

O jeito clássico: o programa escreve numa UART, e um [adaptador USB-UART](help:usb_ttl) passa isso para o computador.

1. Crie um projeto a partir do exemplo **Serial Hello**.
2. Ligue o adaptador à UART da placa: **TX da placa → RX do adaptador**, **RX da placa → TX do adaptador**, **GND → GND**. Os pinos da sua placa estão no código do exemplo e no painel Alvo.
3. Escolha o adaptador na aba **UART** e a velocidade (115200 no exemplo) e pressione "Conectar".

O monitor mostra texto ou bytes (HEX) e consegue enviar linhas para a placa.

## Qual escolher

- Você tem um ST-Link: **RTT**, rápido, sem fios, com cores por nível de mensagem.
- O programa precisa falar com outro dispositivo (um modem, um GPS, um programa no computador): **UART**.
