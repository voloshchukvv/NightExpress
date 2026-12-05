# USB DFU：开发板的 USB

**STM32F4** 芯片有一个通过芯片自身 USB 工作的引导加载程序（**DFU** 模式）。带这种芯片和 USB 接口的开发板只用一根线就能烧录：不需要 ST-Link，也不需要适配器。

## 适用哪些开发板

- **Black Pill**（STM32F401、STM32F411）；
- **WeAct F405 / F412 / F446**（64 引脚核心板）；
- USB 接口接到 PA11/PA12 的 **STM32F407** 和 **STM32F429** 开发板。

**STM32F1** 开发板（Blue Pill）不行：它们的引导加载程序不支持 DFU。

## 一次性准备

NightExpress 使用 **dfu-util** 工具烧录：

<!-- only: mac -->
- **macOS：** `brew install dfu-util`
<!-- end -->
<!-- only: linux -->
- **Linux：** `sudo apt install dfu-util`（或你的发行版中的对应软件包）；如果不想用 sudo，需要为 `0483:df11` 添加 udev 规则。
<!-- end -->
<!-- only: windows -->
- **Windows：** 安装 dfu-util，并为“STM32 BOOTLOADER”设备安装 **WinUSB** 驱动（最简单的方法是用 Zadig 工具）。
<!-- end -->

没有 dfu-util 时，NightExpress 会告诉你如何安装。

## 烧录

1. 用 USB 线连接开发板（要能传数据的线，不能只是充电线）。
2. 启动引导加载程序：
   - **按住 BOOT0**；
   - 按下并松开 **Reset（NRST）**；
   - **松开 BOOT0**。
3. **STM32 BOOTLOADER** 会出现在**选择设备**菜单中：选中它。
4. **构建并烧录**。写入完成后，程序会自动启动。

## 出现问题时

- **设备没有出现**：重复第 2 步，按住 BOOT0 的时间长一点，再按一次 Reset。有些 Black Pill 第一次不成功：这是板子的小毛病，多试几次。
- 换一根线或换一个 USB 口（不要通过集线器）。
<!-- only: windows -->
- 在 Windows 上没有 WinUSB 驱动时，dfu-util 看不到设备。
<!-- end -->
- 即使板子上的程序弄坏了 USB 或时钟，BOOT0 + Reset 后引导加载程序仍然会启动：DFU 不依赖你的程序。
