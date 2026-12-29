"""Select the USB serial port without opening unrelated devices."""
from serial.tools import list_ports


def usb_ports():
    return sorted(p for p in list_ports.comports()
                  if p.vid is not None or p.device.startswith(('/dev/ttyACM', '/dev/ttyUSB')))


def detect_s3(ports):
    matches = [p.device for p in ports if (p.vid, p.pid) == (0x303a, 0x1001)]
    return matches[0] if len(matches) == 1 else None


def choose_port(allow_demo=True):
    import tkinter as tk
    from tkinter import ttk
    from pathlib import Path

    from .lcd_gui import ACCENT, BG, EDGE, MUTED, TEXT

    root = tk.Tk()
    root.title('MAYATECH  ·  选择串口')
    root.resizable(False, False)
    root.configure(bg=BG)
    face = ('Noto Sans CJK SC', -16)
    box = tk.Frame(root, bg=BG)
    box.pack(padx=28, pady=24)
    tk.Label(box, text='MAYATECH   /   涵道测力计', bg=BG, fg=TEXT,
             font=(face[0], -21, 'bold')).pack(anchor='w')
    tk.Label(box, text='将数据线接到 ESP32-S3 原生 USB 口，选择串口。', bg=BG,
             fg=MUTED, font=face).pack(anchor='w', pady=(8, 14))
    port = ttk.Combobox(box, width=40, font=('DejaVu Sans Mono', -17))
    port.pack(fill='x', ipady=4)
    hint = tk.Label(box, text='', bg=BG, fg=MUTED, font=(face[0], -15))
    hint.pack(anchor='w', pady=(8, 20))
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

    def demo():
        nonlocal result
        result = 'demo'
        root.destroy()

    def action(text, callback, primary=False):
        tk.Button(box, text=text, command=callback, font=face, cursor='hand2',
                  relief='flat', highlightthickness=0, bd=0, bg=ACCENT if primary else EDGE,
                  fg=BG if primary else TEXT, padx=15, pady=7).pack(
                      side='right' if primary else 'left', padx=(0, 0 if primary else 9))

    action('刷新', refresh)
    if allow_demo:
        action('示例回放', demo)
    action('开始采集', connect, True)
    root.bind('<Return>', connect)
    refresh()
    root.mainloop()
    return result
