# 开发、测试与分享

[返回项目首页](../README.md)

从项目根目录运行命令。Python 3.10+ 可直接执行离线测试。实时采集需要 pyserial，窗口需要 Tk，波形工具还需要 NumPy 和 Matplotlib。

## 先用样本验证

```bash
python3 -m unittest -v
python3 tests/check_firmware.py
```

第一条命令覆盖拆包、损坏恢复、序号回绕、换单位、符号、无信号和共模漂移。第二条需要小端主机和支持 C++17 的 g++，它用 [replay.cpp](../tests/replay.cpp) 直接调用固件解码器，与 Python 回放逐帧比对时间、矩阵、数字、单位、符号及去皮位。测试程序编译到系统临时目录，不会连接串口。

可在第二条命令后追加自己的连续 .lcd 或 ADC CSV 文件。对照测试要求输入完整、无丢包。测试通过表示两端行为一致，移植到新屏幕仍需对照实物。

## 改动位置

| 内容 | 文件 |
| --- | --- |
| 板上采样与串口发送 | [LCD_S3.ino](../firmware/LCD_S3/LCD_S3.ino) |
| 固件相位、段码和符号 | [lcd_decoder.h](../firmware/LCD_S3/lcd_decoder.h) |
| 电脑拆包和离线解码 | [lcd_stream.py](../desktop/lcd_stream.py)、[digits.json](../desktop/digits.json) |
| 命令行、采集和保存 | [app.py](../desktop/app.py) |
| 读数窗口 | [lcd_gui.py](../desktop/lcd_gui.py) |
| 波形工具 | [waveform.py](../desktop/waveform.py) |

调整解析逻辑后，请同步更新两端实现，补充对应样本或测试，再按[硬件指南](hardware.md)编译。实机回归时检查负值过零、单位切换、去皮、关机后读数清空，以及串口中断后的恢复行为。

## 生成开源压缩包

```bash
python3 tools/package_source.py
python3 -m zipfile -l dist/LCD_S3.zip
```

生成的 ZIP 只包含 [打包清单](../tools/package_source.py) 中列出的文件，解压后顶层为 LCD_S3。增加源码或文档时请同步更新清单。发布前检查示例和截图中是否包含主机名、设备标识、时间或路径等信息。

本地记录放在 `recordings/`，个人备份及原始测量放在 `local/`，两者均不进入发布包。`.gitignore` 用于排除本机文件，提交前仍需核对待提交清单。不要将整个工作目录直接上传。项目按 [MIT](../LICENSE) 许可分发。
