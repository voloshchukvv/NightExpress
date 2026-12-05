# 日志：RTT 和 UART

有两种方式可以查看程序输出的内容。

## RTT：通过 ST-Link，无需额外接线

使用 **RTT**（Real-Time Transfer）时，程序把消息写入自身内存中的缓冲区，[ST-Link](help:stlink) 通过同样的 SWD 线读取它们。不需要适配器，也不占用额外的引脚。

1. 用 **RTT Hello** 示例创建项目：它已经使用了 `defmt` 和 `defmt-rtt`。或者向项目中添加一个[模块](help:modules)：它会自动添加这两个库。
2. 在代码中写：

   ```rust
   defmt::info!("temperature: {}", t);
   defmt::warn!("pressure out of range");
   ```

3. 通过 ST-Link **构建并烧录**：**RTT** 标签页会自动打开并显示消息。

`defmt` 消息是压缩过的：在开发板上占用的空间和时间都很少，由电脑上的 probe-rs 解码。

## UART 监视器：通过 USB 转 UART 适配器

经典的方式：程序向 UART 写数据，[USB 转 UART 适配器](help:usb_ttl)把它传给电脑。

1. 用 **Serial Hello** 示例创建项目。
2. 把适配器接到开发板的 UART：**开发板 TX → 适配器 RX**，**开发板 RX → 适配器 TX**，**GND → GND**。你的开发板的引脚写在示例代码中，也显示在“目标”面板上。
3. 在 **UART** 标签页中选择适配器和波特率（示例中为 115200），然后点击“连接”。

监视器可以显示文本或字节（HEX），也可以向开发板发送文本行。

## 用哪一种

- 有 ST-Link：用 **RTT**，速度快，不用接线，还会按消息级别着色。
- 程序需要与其他设备（调制解调器、GPS、电脑上的程序）通信：用 **UART**。
