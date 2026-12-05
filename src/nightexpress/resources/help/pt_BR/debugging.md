# Depuração

A depuração para o programa numa linha escolhida para você ver o que está acontecendo: onde ele está, o que as variáveis contêm, e seguir passo a passo. Funciona só por um [ST-Link](help:stlink).

## Começando

1. Clique à esquerda de um número de linha no editor (ou pressione **F9** na linha do cursor): aparece um ponto vermelho, um **ponto de parada**.
2. Pressione **F5** ou o botão com o inseto na barra de ferramentas.
3. O NightExpress compila o programa, verifica o chip, grava o programa e o inicia. O programa para no primeiro ponto de parada; sem pontos de parada, no início de `main`.

## Numa parada

- O editor destaca a linha que **ainda vai ser executada**.
- A aba **Depuração** embaixo: a **pilha de chamadas** à esquerda (qual função chamou qual), as **variáveis** à direita: locais (Variables), os registradores do núcleo (Registers) e globais (Static). Variáveis com campos se abrem.
- A saída [RTT](help:logs) continua chegando durante a depuração.

## Teclas

| Tecla | Ação |
|---|---|
| F5 | continuar até o próximo ponto de parada |
| F6 | pausar: parar o programa onde ele está |
| F10 | passar por cima da linha (as funções nela rodam inteiras) |
| F11 | entrar numa função |
| <kbd>Shift+F11</kbd> | sair da função atual |
| <kbd>Shift+F5</kbd> | parar a depuração: o programa continua rodando na placa |

Os mesmos botões substituem "Compilar" e "Compilar e gravar" na barra de ferramentas.

## Bom saber

- **Um ponto de parada "se muda" para outra linha.** O compilador otimiza o código, e nem toda linha aceita uma parada. O ponto vai então para a próxima linha que aceita.
- **"optimized out".** Depois da otimização algumas variáveis vivem só em registradores ou desaparecem. O perfil **dev** tem menos delas que o **release**.
- **Passar por cima de um atraso longo** (`cortex_m::asm::delay`) pode demorar: o probe-rs então para o núcleo à força e avisa no log.
- Os pontos de parada ficam salvos com o projeto e acompanham o código quando você acrescenta linhas acima deles.
- Durante a depuração o ST-Link está ocupado: "Compilar e gravar" encerra a sessão primeiro.
