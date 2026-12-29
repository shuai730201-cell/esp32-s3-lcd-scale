# 记录、回放与串口协议

[返回项目首页](../README.md)

## 采集和保存

```bash
python3 lcd_live.py /dev/ttyACM0 --cli --seconds 60
python3 lcd_live.py /dev/ttyACM0 --raw --output recordings
```

第一条只记录一分钟，第二条打开窗口并额外保存原始采样。实际端口以电脑为准。默认输出目录是当前工作目录中的 `recordings/`。每次启动和跨过本地整点后收到数据时新建文件。每个完整扫描周期写一行 CSV，读数相同也保存。每秒刷新一次文件缓冲，正常退出时关闭文件。突然断电可能丢失尚未落盘的数据。

持续亮屏时 CSV 约 0.7～0.9 GB/天，启用 `--raw` 后同名 .lcd 额外约 12.8 GB/天。实际大小随采样率、显示内容和开机时间变化。不会自动删除旧文件。串口断开后重试原端口，连接恢复前无法补录。重新连接会丢弃旧串口缓存。

## CSV 列

分析示数时筛选 `event=frame` 且 `stable_value` 非空的记录，同时保留单位。零是有效数值，空字段表示未确认。计算连续时间差时优先使用设备时间，设备复位后应分段处理。

| 字段 | 含义 |
| --- | --- |
| host_time | 电脑处理时间，带本地时区，精确到毫秒 |
| device_us、scan_end_us | 该帧开始和末阶段的设备微秒时间。事件行使用包时间 |
| event | frame、connected、disconnected、reset、no_scan 或 lost_N |
| stable_value、unit | 两帧确认的带符号数值和 g 或 oz |
| candidate_value | 单帧候选值，可能混入切换过程的数字 |
| candidate_low4、stable_low4 | 不带符号和小数点的数字串，仅用于诊断段码 |
| SEG1_to_SEG10 | 10 列四位段码，1 表示点亮 |
| tare_bit | 推测的去皮状态位 |
| packet、lost_packets、crc_errors | 读数包序号、连接内累计缺包数、校验失败数 |
| raw_lost、invalid_adc_rows | 原始包序号缺口、芯片端累计无效采样行数，后者上限 65535 |

`no_scan` 在进入无扫描状态时记录一次。CSV 不重复保存无扫描心跳。问号表示某一位无法识别。

## 离线回放

```bash
python3 lcd_live.py --replay examples/adc/changing.csv
python3 lcd_live.py --replay examples/modes.lcd --decoded-csv decoded.csv
python3 lcd_live.py --replay examples/modes.lcd --export-csv raw.csv
```

输出文件必须是新文件。回放输入可以是 LCD1 二进制流或首行为 `time_us,CH1,...,CH14` 的原始 ADC CSV。实时结果 CSV 和回放导出的解码 CSV 都不能当作 ADC 输入。回放结果没有主机接收时间和连接事件。使用 `--codes` 可在回放时试验另一张数字表。

## 二进制协议

串口配置 921600，按小端解析。每个包最后 4 字节为前面全部字节的 CRC32，与 Python `zlib.crc32` 一致。LCD1 和 LCD2 使用相互独立的 32 位序号。校验失败后程序重新搜索包头。

**LCD2 读数包** 每包 48 字节。芯片主动发送，Python 结构为 `<4sIQQ10s4scBhHI`。

| 字节偏移 | 内容 |
| --- | --- |
| 0～3 | ASCII LCD2 |
| 4～7 | 包序号 |
| 8～15、16～23 | 开始、结束微秒时间，各 64 位 |
| 24～33 | 十个段码，每字节低四位有效，bit 3 对应 COM1 |
| 34～37 | 四位 ASCII 数字，可能有空格或问号 |
| 38 | g 为克，o 为十分之一盎司，短横线表示未知 |
| 39 | bit 0～4 依次为数值有效、矩阵重复、负号、去皮、完整扫描 |
| 40～41 | 有符号 16 位整数，单位为 o 时除以 10 |
| 42～43 | 无效 ADC 行累计数 |
| 44～47 | CRC32 |

同时检查完整扫描、有效和重复标志后再使用确认值。无完整扫描时约每 100 ms 发一个心跳包，flags 为 0，此时不能将数值字段当作有效的零读数。

**LCD1 原始包** 每包 300 字节。电脑发送 ASCII `R` 开启并每秒续订，3 秒未续订后自动关闭，`D` 立即停止原始流。包头 LCD1 和序号共 8 字节，接着是 8 行各 36 字节的采样，最后是 CRC32。每行由 64 位微秒时间和按 GPIO1～14 顺序排列的 14 个 16 位原码构成。正常范围 0～4095，转换失败时固件用 65535 标记。电脑端只将校验通过的 LCD1 包写入 .lcd。
