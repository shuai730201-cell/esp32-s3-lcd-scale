# 接线与烧录

[返回项目首页](../README.md)

## 1. 先确认屏幕类型

实物见[改装照片](../实物.jpg)。逐路电平、探头倍率、时基和照片见[14 路示波器实测](scope/README.md)。

本次改装的 MAYATECH 涵道测力计使用四路公共端、十路段选端的被动段码 LCD，实测 1/4 Duty、1/3 Bias。信号相对测力计的 GND 约有 0、1、2、3 V 四个电平，整屏扫描频率约 60.3 Hz。

**LCD 排线从上到下共 14 根信号线。** 最上方第 1 根接 GPIO1，依次往下，最下方第 14 根接 GPIO14。另接一根 GND 共地线。项目首页有[逐根接线表](../README.md)。

接线前先核对目标设备的电压范围、参考地和波形。其他型号可能采用不同驱动电压，不能只按引脚数照接。COM 是交流扫描信号，不能当作 GND。固件将 14 路 GPIO 用作 ADC 输入，保留测力计原有驱动。

| LCD 引脚 | ESP32-S3 | 信号 | 用途 |
| --- | --- | --- | --- |
| 1～4 | GPIO1～4 | COM1～4 | 四路公共扫描 |
| 5 | GPIO5 | SEG1 | 负号、去皮等状态（推断） |
| 6 | GPIO6 | SEG2 | g 或 oz |
| 7、8 | GPIO7、8 | SEG3、4 | 左起第一位 |
| 9、10 | GPIO9、10 | SEG5、6 | 左起第二位 |
| 11、12 | GPIO11、12 | SEG7、8 | 左起第三位、盎司小数点 |
| 13、14 | GPIO13、14 | SEG9、10 | 最右一位 |
| 测力计的 GND | GND | 参考地 | 共地 |

GPIO1～10 属于 ADC1，GPIO11～14 属于 ADC2。ESP32-S3 的 ADC2 连续 DMA 采集存在硬件限制，因此固件使用单次转换，依次读取各通道。初始化后由采样任务独占两个 ADC，不启用 Wi-Fi。参考乐鑫的 [GPIO 表](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/gpio.html) 和 [ADC 连续模式限制](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/adc/adc_continuous.html#hardware-limitations)。

## 2. 编译与上传

验证环境为 Arduino-ESP32 4.0.0、ESP-IDF 6.1.1，参考板配备 16 MB Flash 和 8 MB OPI PSRAM。项目使用 S3 专用的底层 ADC 接口。开发板核心或芯片不同，需要重新验证。

在 Arduino IDE 中安装 Espressif 的 ESP32 开发板包，打开 [LCD_S3.ino](../firmware/LCD_S3/LCD_S3.ino)。选择 ESP32S3 Dev Module，USB Mode 选择 Hardware CDC and JTAG，启用 USB CDC On Boot。使用原生 USB 接口，按实物选 Flash 和 PSRAM。保持同目录的 `lcd_decoder.h` 一起编译。

已安装对应开发板包时也可在项目根目录使用 Arduino CLI。下列参数适用于参考板。先编译，确认串口和板型后再上传。上传会替换板上程序并重启，需先关闭正在使用串口的软件。

```bash
arduino-cli core list
arduino-cli board list
board='esp32:esp32:esp32s3:USBMode=hwcdc,CDCOnBoot=cdc,FlashSize=16M,PSRAM=opi'
arduino-cli compile -b "$board" firmware/LCD_S3
arduino-cli upload -b "$board" -p /dev/ttyACM0 firmware/LCD_S3
```

## 3. 确认接线

启动 `python3 lcd_live.py /dev/ttyACM0`。先确认空载读数，再做一次换单位、归零和反向操作。若有可见的原屏，记录同一时刻的数字、符号、单位，对照 CSV 的 `SEG1_to_SEG10`。

| 现象 | 优先检查 |
| --- | --- |
| 提示串口重连 | 串口名、访问权限、USB CDC 设置，关闭串口监视器 |
| 等待测力计开机或扫描信号 | 测力计是否自动关机、参考地、COM 是否接到 GPIO1～4 |
| 14 路同步起伏 | 核对 GND 与排线。悬空信号不能作为有效扫描 |
| 有候选值却没有确认值 | 查看单位和小数点组合、扫描顺序、段码是否与参考屏不同 |
| 终端显示乱码 | 固件默认发二进制包，使用配套接收程序 |

进一步定位请参考[波形采集与段码推导](decoding.md)。
