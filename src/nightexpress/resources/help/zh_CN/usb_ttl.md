# USB-TTL 和 UART 引导加载程序

每颗 STM32 都有内置的**引导加载程序**，可以通过 UART 接收程序。所以不用 ST-Link，用普通的 USB 转 UART 适配器也能烧录开发板。

这种方式更慢，也不太方便：每次都要切换 BOOT0，而且[调试](help:debugging)和 [RTT](help:logs) 需要 ST-Link。但作为备用方案，它能救急。

## 适配器

任何 USB 转 UART 适配器都可以：**CH340**、**CP2102**、**FT232**、**PL2303**。

- 如果适配器有电平开关或跳线，请设为 **3.3V**。大多数 STM32 的 PA9/PA10 输入能耐受 5 V，但 3.3 V 更安全。
<!-- only: windows -->
- Windows 可能需要适配器芯片的驱动（CH340 或 CP210x）。
<!-- end -->

## 接线

接线要**交叉**：适配器的发送端接芯片的接收端，反之亦然。

| 适配器 | 开发板 | 说明 |
|---|---|---|
| TX | PA10 | 芯片的 RX（USART1） |
| RX | PA9 | 芯片的 TX（USART1） |
| GND | GND | 共地 |
| 3.3V | 3.3V | 仅当开发板没有其他电源时 |

选中适配器后，右侧的**目标**面板会显示你的开发板上的这些引脚。

## 烧录

1. 连接适配器，并在**选择设备**菜单中选中它。
2. 点击**构建并烧录**。NightExpress 会提示你启动引导加载程序：
   - **BOOT0 = 1**：在 Blue Pill 上把上面的跳线帽移到 1；在 Black Pill 和 WeAct 开发板上按住 BOOT0 按钮；
   - 按下并松开 **Reset**。
3. 写入完成后，**把 BOOT0 改回 0**（跳线帽移回，或松开按钮）并按下 Reset：你的程序就会启动。

## 适用哪些开发板

- **STM32F1**（Blue Pill、Blue Pill Plus、Nucleo-F103RB）和 **STM32F4**（Black Pill、WeAct F405/F412/F446、F407/F429 开发板）：可以，通过 PA9/PA10 上的 USART1。
- **小型 G030/G031/C011 开发板**（TSSOP20）：不行，它们没有 BOOT0 引脚；请[用 ST-Link](help:stlink) 烧录。
- **其他新款开发板**（G0、G4、H5、H7、U5、WB）：目前在 NightExpress 中只能通过 ST-Link 烧录。

## 出现问题时

- **引导加载程序没有响应**：最常见的原因是 TX 和 RX 接反了。把它们对调。
- 检查按下 Reset **的那一刻** BOOT0 是否确实为 1。Blue Pill 的跳线帽必须插牢。
- 断开 PA9/PA10 上的其他东西（显示屏、模块）。
- 其他程序（终端、Arduino IDE）可能占用着端口：关闭它。NightExpress 会自动释放自己的 UART 监视器。
