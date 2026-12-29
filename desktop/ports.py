"""Select the USB serial port without opening unrelated devices."""
from serial.tools import list_ports


def usb_ports():
    return sorted(p for p in list_ports.comports()
                  if p.vid is not None or p.device.startswith(('/dev/ttyACM', '/dev/ttyUSB')))


def detect_s3(ports):
    matches = [p.device for p in ports if (p.vid, p.pid) == (0x303a, 0x1001)]
    return matches[0] if len(matches) == 1 else None


def choose_port():
    import tkinter as tk
    from tkinter import ttk
    from pathlib import Path

    root = tk.Tk()
    root.title('LCD_S3  ·  选择串口')
    root.resizable(False, False)
    box = ttk.Frame(root, padding=22)
    box.pack()
    ttk.Label(box, text='连接 ESP32-S3', font=('Noto Sans CJK SC', 15, 'bold')).pack(anchor='w')
    ttk.Label(box, text='请用数据线连接原生 USB 口，然后刷新并选择串口。').pack(anchor='w', pady=8)
    port = ttk.Combobox(box, width=48)
    port.pack(fill='x')
    hint = ttk.Label(box, text='')
    hint.pack(anchor='w', pady=10)
    result = None

    def refresh():
        devices = usb_ports()
        names = [p.device for p in devices]
        port['values'] = names
        port.set(detect_s3(devices) or (names[0] if len(names) == 1 else ''))
        hint.config(text='未发现 USB 串口，也可以手动输入设备路径。' if not names
                    else '请选择对应的串口。')

    def connect(*_):
        nonlocal result
        device = port.get().strip()
        if not device.startswith('/dev/') or not Path(device).is_char_device():
            hint.config(text='请输入有效的串口路径，例如 /dev/ttyACM0。')
            return
        result = device
        root.destroy()

    ttk.Button(box, text='刷新', command=refresh).pack(side='left')
    ttk.Button(box, text='开始采集', command=connect).pack(side='right')
    root.bind('<Return>', connect)
    refresh()
    root.mainloop()
    return result
