# ST-Link（SWD）

ST-Link 是 ST 的编程器和调试器。它通过 **SWD** 与芯片通信：两根信号线加地线。这是使用 NightExpress 的主要方式：带芯片检查的烧录、[调试](help:debugging)和 [RTT 日志](help:logs)都只能通过它进行。

## ST-Link 的种类

- **ST-Link V2“U 盘”款**：金属外壳的廉价编程器。引脚名称印在外壳上，而且不同批次的顺序不一样，所以**一定要看外壳上的标签**，不要看网上的接线图。
- **ST 原装 ST-Link V2 / V3**：原装编程器，带 20 针接口。
- **Nucleo 开发板**：ST-Link 集成在开发板的上半部分。

## 接线

| ST-Link | 开发板 | 芯片引脚 |
|---|---|---|
| SWDIO | DIO / IO / SWDIO | PA13 |
| SWCLK | CLK / SWCLK | PA14 |
| GND | GND / G | — |
| 3.3V | 3V3 / 3.3 | —（供电，见下文） |

大多数开发板在边缘有一个专门的 4 针排针：

- **Blue Pill**：板子末端的排针，`3.3 IO CLK GND`（或 `3V3 DIO DCLK GND`）。
- **Black Pill 和 WeAct 开发板**：`3V3 DIO CLK GND` 排针（有些是反的：`GND CLK DIO 3V3`）。顺序总是印在板子上。
- **长排针的开发板（F407、H743 核心板等）**：找 PA13 和 PA14，或者单独的 SWD 接口（通常是 2×10 的“JTAG”接口或 4 针接口）。
- **Nucleo**：不用接线：用上方的接口把开发板插到 USB 上即可。**CN2** 跳线帽必须插着（出厂时就是这样）。

**RST**（NRST）线是可选的。当程序关闭了 SWD 时它会有帮助（见下文）。

## 供电

- 如果开发板**没有**其他电源，ST-Link 通过 **3.3V** 给它供电。
- 如果开发板已经由自己的 USB 或电源供电，只接 **SWDIO、SWCLK 和 GND**。两个 3.3 V 电源接在一起可不是好主意。
- **绝对不要**把 ST-Link 的 **5V** 接到 3.3 V 引脚上。

## BOOT0 跳线

使用 ST-Link 时，**BOOT0 必须为 0**（在 Blue Pill 上：上面的跳线帽接 0）。为 1 时，芯片复位后启动的是内置引导加载程序，而不是你的程序。

## 烧录

1. 把 ST-Link 连接到电脑和开发板。
2. 在**选择设备**菜单中选中它：它的名称是“ST-Link”。
3. **构建并烧录**。NightExpress 会先检查开发板上的芯片是否是项目所针对的芯片，然后写入并校验程序。

## 出现问题时

- **“未找到 ST-Link”**：换一根线或换一个 USB 口。
<!-- only: windows -->
  Windows 可能需要 ST-Link 驱动（STSW-LINK009）。
<!-- end -->
<!-- only: linux -->
  Linux 需要 probe-rs 的 udev 规则。
<!-- end -->
- **“ST-Link 正被占用”**：关闭 STM32CubeIDE、STM32CubeProgrammer、OpenOCD 或另一个 probe-rs。
- **“芯片没有响应”**：检查接线（SWDIO 和 SWCLK 经常接反）、供电以及 BOOT0 = 0。
- **程序关闭了 SWD**（把 PA13/PA14 用作其他用途，或进入了睡眠）：按住开发板的 Reset 按钮，点击“构建并烧录”，一秒后松开 Reset。或者把 ST-Link 的 RST 接到开发板的 NRST。
- **ST-Link V2“U 盘”款不支持新芯片**：用 ST 的工具（ST-LinkUpgrade）更新它的固件。
- **连接的是另一款芯片**：项目选错了开发板。见[选择开发板](help:boards)。
