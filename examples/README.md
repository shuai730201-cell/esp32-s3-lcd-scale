# 回放样本

这些片段来自同一台 MAYATECH 涵道测力计的采样。只保留相对时间、采样和解码字段，不含主机时间、串口标识或完整会话。样本使用早期的逐路采集固件，采样间隔约 0.7 ms，与当前高速固件不同。

| 输入 | 预期结果 |
| --- | --- |
| [adc/no_signal.csv](adc/no_signal.csv) | 500 行，缺少有效扫描，不应解码出零读数 |
| [adc/incomplete.csv](adc/incomplete.csv) | 500 行，扫描不完整，不应输出读数 |
| [adc/zero.csv](adc/zero.csv) | 500 行，21 个有效帧，0 g |
| [adc/changing.csv](adc/changing.csv) | 500 行，20 个有效帧，1700 → 1798 → 1879 g |
| [modes.lcd](modes.lcd) | 590 个 LCD1 包，4720 行，202 个有效帧。含 −0.5 oz、31.6 oz 和 896 g |

二进制片段从完整会话中连续截取，设备时间与序号从零重新计算，CRC 已更新。用 [decoded.csv](decoded.csv) 对照回放结果。确认值字段留空的行不应参与读数统计。

从项目根目录运行 `python3 lcd_live.py --replay examples/modes.lcd`。[回放与导出说明](../docs/data.md)
