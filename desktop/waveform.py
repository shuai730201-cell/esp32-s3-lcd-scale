"""从 LCD1 连续数据流截取 500 行，生成原格式 CSV 和波形图。"""
import sys
import time
from datetime import datetime
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from .lcd_stream import HEADER, SIZE, Packets, open_port


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else '/dev/ttyACM0'
    data = []
    packets = Packets()
    with open_port(port) as ser:
        ser.read(12000)
        ser.reset_input_buffer()
        ser.write(b'R')
        deadline = time.monotonic() + 5
        while len(data) < 500 and time.monotonic() < deadline:
            for _, rows, gap in packets.feed(ser.read(SIZE)):
                if gap:
                    data.clear()
                data.extend(rows)

    if len(data) < 500:
        raise SystemExit(f'未收到 500 组连续采样，只收到 {len(data)} 组。请检查串口和固件。')

    data = np.array(data[:500])
    data[:, 0] -= data[0, 0]
    t = data[:, 0] / 1000

    directory = Path('recordings') / 'waveforms'
    directory.mkdir(parents=True, exist_ok=True)
    filename = str(directory / datetime.now().strftime('LCD_%Y%m%d_%H%M%S_%f'))

    np.savetxt(
        filename + '.csv', data,
        delimiter=',',
        fmt='%d',
        header=','.join(HEADER),
        comments=''
    )

    print("========== 采集成功 ==========")
    print("采集数量:", len(data))
    print("采样频率:", round(1e6 / np.mean(np.diff(data[:,0]))), "Hz")
    print("保存文件:", filename + '.csv')

    fig, axes = plt.subplots(7, 2, figsize=(16, 12), sharex=True)

    for i, ax in enumerate(axes.flat):
        y = data[:, i+1]

        ax.plot(t, y, color='#1677ff', linewidth=1)
        ax.set_title(f'LCD PIN {i+1}')
        ax.set_ylim(-100, 4200)
        ax.set_yticks([0, 1024, 2048, 3072, 4095])
        ax.grid(alpha=0.3)

        print(f'PIN {i+1:2d}: MIN={y.min():4d} '
              f'MAX={y.max():4d} AVG={y.mean():7.1f}')

    plt.tight_layout()
    plt.savefig(filename + '.png', dpi=150)
    plt.show()
