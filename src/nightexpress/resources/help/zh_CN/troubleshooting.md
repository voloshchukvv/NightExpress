# 遇到问题时

## 构建

| 你看到的情况 | 怎么办 |
|---|---|
| 首次构建“卡住”很久 | rustup 在下载工具链，cargo 在下载库。这需要几分钟，只有第一次会这样。 |
| “未找到 cargo” | 从 rustup.rs 安装 Rust，然后重启 NightExpress。**帮助 → 检查 Rust 工具**会显示缺少什么。 |
| 代码中有错误 | **问题**标签页：单击即可打开对应的行。F8 / <kbd>Shift+F8</kbd> 跳到下一个 / 上一个。 |
| 程序放不进闪存 | 把配置切换为 **release**（代码更小），或删掉不需要的部分。“目标”面板会显示已用多少。 |

## 烧录

| 你看到的情况 | 怎么办 |
|---|---|
<!-- only: windows -->
| 未找到 ST-Link | 检查线、USB 口，Windows 上检查驱动。见 [ST-Link](help:stlink)。 |
<!-- end -->
<!-- only: mac, linux -->
| 未找到 ST-Link | 检查线、USB 口。见 [ST-Link](help:stlink)。 |
<!-- end -->
| ST-Link 正被占用 | 关闭 STM32CubeIDE、CubeProgrammer、OpenOCD 或另一个 probe-rs。 |
| 芯片没有响应 | 检查 SWDIO/SWCLK/GND 接线、供电，以及 **BOOT0 = 0**。如果程序关闭了 SWD，请按住 Reset 烧录。 |
| 连接的是另一款芯片 | 选错了开发板：对比一下芯片上的丝印。见[选择开发板](help:boards)。 |
| UART 引导加载程序没有反应 | 对调 TX 和 RX，检查按 Reset 时 BOOT0 = 1。见 [USB-TTL](help:usb_ttl)。 |
<!-- only: windows -->
| DFU 设备没有出现 | 重新 BOOT0 + Reset，换一根线；Windows 上安装 WinUSB 驱动。见 [USB DFU](help:usb_dfu)。 |
<!-- end -->
<!-- only: mac, linux -->
| DFU 设备没有出现 | 重新 BOOT0 + Reset，换一根线。见 [USB DFU](help:usb_dfu)。 |
<!-- end -->

## 烧录之后

| 你看到的情况 | 怎么办 |
|---|---|
| LED 不闪烁 | 检查 `src/main.rs` 中的 LED 引脚；在 Blue Pill 上把 BOOT0 改回 0 并按下 Reset。 |
| RTT 标签页是空的 | 程序必须使用 `defmt-rtt`（RTT Hello 示例），并且必须通过 ST-Link 烧录。 |
| UART 监视器中是乱码 | 波特率不对：设置成代码中的值（通常是 115200）。 |
| 模块没有响应 | 检查 3.3V 供电、SCL/SDA 是否接反、模块地址。见[模块](help:modules)。 |

## 调试

| 你看到的情况 | 怎么办 |
|---|---|
| 断点是灰色的或跑到了另一行 | 优化后这一行没有代码：断点会移到下一行。见[调试](help:debugging)。 |
| 变量显示“optimized out” | 把配置切换为 **dev**。 |
