# MAYATECH 涵道测力计数字化采集与上位机直连改造

本项目保留 MAYATECH 涵道测力计原有的 LCD 驱动，用 ESP32-S3 采集 14 路屏幕信号，在板上解码示数、正负号和单位（g / oz）。上位机通过 USB 直连 ESP32-S3，实时显示测力计读数，并按小时保存 CSV。

![MAYATECH 涵道测力计、引出的 LCD 信号线和 ESP32-S3](实物.jpg)

*改装实物。图中右下方是引出信号线的电路板，后方是通过 USB 接入电脑的 ESP32-S3。按排线位置编号，线色仅供参考。*

## 改装步骤

1. **定位信号。** 断电后找到 LCD 排线和逻辑板 GND，从排线上方开始标 1～14。先拍照记录方向，避免翻转电路板后数反。
2. **用示波器复核。** 参照[14 路测量记录和照片](docs/scope/README.md)逐路检查信号。前四路为 COM，整轮约 16.58 ms。这台设备的 LCD 有约 0、1、2、3 V 四个电平。
3. **引线。** 核对电平后断电，按下表将每根信号线并接到同号 GPIO，另接 GND。检查相邻引脚间有无短路，固定引线，保留原驱动。
4. **烧录和连接。** 按[硬件指南](docs/hardware.md)选择 ESP32-S3 板型和 USB CDC 参数，烧录固件。电脑用数据线连接开发板原生 USB 口。
5. **启动上位机。** 运行下方的免安装版或源码版。先检查空载和换单位，再检查方向。点击「记录目录」查看原始 CSV。

**示波器照片怎么读？** 本次探头手柄为 10X，仪器通道菜单为 1X，屏显 100 mV/格换算到引脚约为 1 V/格。第 1 路波形最高到最低约 3 格，第 5 路约 1 格。这个换算只用于示波器读图，与推力示数无关。

| [第 1 路 · COM1](docs/scope/1.jpg) | [第 5 路 · SEG1](docs/scope/5.jpg) | [第 14 路 · SEG10](docs/scope/14.jpg) |
| --- | --- | --- |
| ![公共端扫描](docs/scope/1.jpg) | ![中间两档电平](docs/scope/5.jpg) | ![个位段选](docs/scope/14.jpg) |

## LCD 接线顺序（从上到下）

**从 LCD 排线最上方的第 1 根数到最下方的第 14 根，依次接 ESP32-S3 的 GPIO1～GPIO14。** 另用一根线将测力计的 GND 接到 ESP32-S3 的 GND。地线不计入这 14 根信号线。

| LCD 排线位置 | ESP32-S3 | LCD 信号 | 显示功能 |
| --- | --- | --- | --- |
| 第 1 根（最上方） | GPIO1 | COM1 | 第 1 路公共扫描 |
| 第 2 根 | GPIO2 | COM2 | 第 2 路公共扫描 |
| 第 3 根 | GPIO3 | COM3 | 第 3 路公共扫描 |
| 第 4 根 | GPIO4 | COM4 | 第 4 路公共扫描 |
| 第 5 根 | GPIO5 | SEG1 | 负号、去皮指示（推断） |
| 第 6 根 | GPIO6 | SEG2 | 单位（g / oz） |
| 第 7 根 | GPIO7 | SEG3 | 左起第 1 位 |
| 第 8 根 | GPIO8 | SEG4 | 左起第 1 位 |
| 第 9 根 | GPIO9 | SEG5 | 左起第 2 位 |
| 第 10 根 | GPIO10 | SEG6 | 左起第 2 位 |
| 第 11 根 | GPIO11 | SEG7 | 左起第 3 位 |
| 第 12 根 | GPIO12 | SEG8 | 左起第 3 位及盎司小数点 |
| 第 13 根 | GPIO13 | SEG9 | 左起第 4 位 |
| 第 14 根（最下方） | GPIO14 | SEG10 | 左起第 4 位 |

14 路 GPIO 均配置为 ADC 模拟输入。COM1～COM4 是扫描信号，不能接地。上表只适用于本次实测的 MAYATECH 涵道测力计。其他型号即使也有 14 根线，接线前仍需核对排线方向、电平和扫描顺序。详见[接线与烧录](docs/hardware.md)和[段码推导](docs/decoding.md)。

## 电脑端显示效果

| 切换单位后显示 896 g | 负向示数 −0.5 oz |
| --- | --- |
| ![克模式和最近变化](docs/reader.png) | ![橙色负数和盎司小数点](docs/negative.png) |

上图来自仓库样本的离线演示。点击 **A－ / A＋** 或按减号、加号调整主数字大小。按 **F11** 切换大字全屏，按 **Esc** 返回。负值带负号并显示为橙色。实时模式额外显示有效帧率、丢包和校验错误。

**读数偏大时**，先核对单位，保持负载不变至少 2 秒，点击「读数核对」。输入同单位的已知参考值，查看中位数、极差和偏差。只有确认空载时才填 0。该操作不会改动实时读数或 CSV。详见[怎样排查偏差](docs/data.md#怎样排查偏差)。

## 没有硬件也可以试

在项目根目录用 Python 3.10 或更高版本运行。图形演示需要 Tk，使用公开样本以 0.25 倍速循环播放，不连接串口、不写入记录。

```bash
python3 lcd_live.py --demo
```

以下终端回放只依赖标准库。

```bash
python3 lcd_live.py --replay examples/adc/changing.csv
python3 lcd_live.py --replay examples/modes.lcd
```

第一条命令会显示 20 个有效帧，依次识别出 1700、1798、1879 g。第二条包含 202 个有效帧，能看到负数、归零附近的变化和 31.6 oz 切换至 896 g。过渡帧可能出现问号。查看[示例解码表](examples/decoded.csv)的 `stable_value` 和 `unit` 两列即可读到确认结果。

## Linux 免安装版

如已拿到 `LCD_S3-Linux-x86_64.tar.gz`，可在 Ubuntu / Debian x86-64 桌面系统解压运行。使用已烧录 LCD2 固件的 ESP32-S3 时，不用再烧录或安装 Python。将文件解压到当前用户可写的目录。

```bash
tar -xzf LCD_S3-Linux-x86_64.tar.gz
cd LCD_S3-Linux-x86_64
./LCD_S3
```

免安装版自动识别唯一的 Espressif USB Serial/JTAG 设备，找不到或有多块板时显示串口选择窗口。用 `./LCD_S3 --select-port` 可强制手动选择。没有设备时可点「示例回放」或运行 `./LCD_S3 --demo`。数据默认保存到可执行文件旁的 `recordings/`。下文为源码版的操作方法。

## 连接实物

1. 按[硬件指南](docs/hardware.md)核对引脚、信号电平和板型，打开 [LCD_S3.ino](firmware/LCD_S3/LCD_S3.ino) 编译并烧录。
2. 安装串口依赖。图形窗口还需要 Tk，Linux 上通常由系统包 `python3-tk` 提供。
3. 开启测力计，查找串口并启动。下例使用 Linux 串口名，其他电脑请替换成实际端口。

```bash
python3 -m pip install -r requirements.txt
python3 -m serial.tools.list_ports
python3 lcd_live.py /dev/ttyACM0
```

同一串口同时只运行一个采集程序。点击「停止并保存」退出。后台运行可用 `python3 lcd_live.py /dev/ttyACM0 --cli`，按 Ctrl+C 结束。

**数据默认写入当前目录的 `recordings/`**。每个完整扫描周期记录一行，重复值也保存。使用 `--raw` 可额外记录 14 路原始 ADC。详见[记录、回放与串口协议](docs/data.md)。

## 项目结构

| 目录 | 内容 |
| --- | --- |
| [firmware/LCD_S3](firmware/LCD_S3/) | Arduino 工程、ADC 采样和芯片端解码器 |
| [desktop](desktop/) | 串口接收、桌面窗口、记录、波形工具和 Python 回放解码器 |
| [examples](examples/) | 可公开的 ADC 样本、二进制片段与预期结果 |
| [docs](docs/) | 接线、解码过程、数据格式及界面截图 |
| [tests](tests/) | Python 单元测试和固件 C++ 解码对照 |
| [tools](tools/) | 生成不含本地记录的源码包 |

根目录保留两个入口。`lcd_live.py` 用于实时读数和回放，`view.py` 用于单次波形采集。

## 适用范围

参考板上测得每秒约 3,940 组 14 路采样，LCD 每秒约 60 次完整扫描。两帧确认从首帧起始到次帧末阶段约需 31 ms，不含测力计自身计算、USB 传输与屏幕刷新。确认值表示连续两次段码一致，不代表推力已稳定或测力计已校准。负号和去皮指示按实测行为推断，特殊显示仍可能无法识别。

[开发与测试](docs/development.md) · [MIT 许可证](LICENSE)
