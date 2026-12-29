"""Live thrust meter readout. The firmware owns numerical decisions."""
from collections import deque
from datetime import datetime
import threading
import time

NAVY = '#10293d'
BG = '#eef3f6'
DIM = '#506a7e'
TEAL = '#007667'
MINT = '#72ead1'
FONT = 'Noto Sans CJK SC'
MONO = 'DejaVu Sans Mono'


class Readout:
    """Bridge brief transitions on screen only, never in saved data."""
    def __init__(self):
        self.clear()

    def clear(self):
        self.last = None
        self.confirmed_at = 0

    def accept(self, frame, now):
        if frame is None:
            self.clear()
            return None, False
        if frame.stable_value:
            self.last, self.confirmed_at = frame, now
            return frame, False
        # Do not carry the previous sign, tare or unit through a mode switch.
        if (self.last and frame.cols[:2] == self.last.cols[:2]
                and frame.unit == self.last.unit and now - self.confirmed_at < 0.070):
            return self.last, True
        self.clear()
        return None, False


def show(args, acquire):
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.title('MAYATECH 涵道测力计数字化采集与上位机直连改造')
    root.geometry('720x484')
    root.minsize(650, 460)
    root.configure(bg=BG)

    def label(parent, text, size, color=NAVY, bold=False, mono=False):
        return tk.Label(parent, text=text, fg=color, bg=parent['bg'], bd=0,
                        font=(MONO if mono else FONT, -size, 'bold' if bold else 'normal'))

    head = tk.Frame(root, bg=BG)
    head.pack(fill='x', padx=20, pady=14)
    label(head, 'MAYATECH 涵道测力计', 20, bold=True).pack(side='left')
    label(head, '   ESP32-S3', 13, DIM, mono=True).pack(side='left')
    status = label(head, '正在连接', 14, DIM, True)
    status.pack(side='right')

    main = tk.Frame(root, bg=NAVY, height=206)
    main.pack(fill='x', padx=20)
    main.pack_propagate(False)
    caption = label(main, '当前示数', 15, '#c7dce7')
    caption.place(x=22, y=15)
    tare = label(main, '', 14, '#ffc683')
    tare.place(relx=1, x=-22, y=15, anchor='ne')
    number = label(main, '—', 110, MINT, True, True)
    number.place(relx=.73, rely=.55, anchor='e')
    unit = label(main, '', 43, '#ffffff', True)
    unit.place(relx=.79, rely=.58, anchor='w')
    unit_name = label(main, '', 15, '#c7dce7')
    unit_name.place(relx=.79, rely=.79, anchor='w')

    recent = tk.Frame(root, bg='white')
    recent.pack(fill='both', expand=True, padx=20, pady=(10, 0))
    label(recent, '最近变化', 14, DIM, True).place(x=18, y=9)
    stats = label(recent, '', 13, DIM)
    stats.place(relx=1, x=-18, y=9, anchor='ne')
    history = []
    for i in range(3):
        ts = label(recent, '', 14, DIM, mono=True)
        ts.place(x=19, y=41+28*i)
        item = label(recent, '', 17, NAVY, True, True)
        item.place(relx=1, x=-19, y=40+28*i, anchor='ne')
        history.append((ts, item))
    bottom = tk.Frame(root, bg=BG)
    bottom.pack(fill='x', padx=20, pady=12)
    path = label(bottom, '等待记录', 12, DIM)
    path.pack(side='left')

    stop = threading.Event()
    snapshots = deque(maxlen=1)
    errors = []
    readout = Readout()
    changes = deque(maxlen=3)
    last_draw = None
    last_stats = last_seen = 0
    last_file = None

    def work():
        try:
            acquire(args, stop, lambda **state: snapshots.append(state))
        except Exception as exc:
            errors.append(str(exc))

    def close():
        stop.set()
        status.config(text='正在保存…')

    def render(frame, msg, now):
        nonlocal last_draw
        displayed, held = readout.accept(frame, now)
        if frame and not displayed:
            msg = '正在确认读数'
        if not frame:
            msg = msg.split(' · ')[0]
        value = displayed.stable_value if displayed else ''
        symbol = displayed.unit if displayed else ''
        tared = displayed and displayed.tare_bit == '1'
        key = (msg, value, symbol, tared, held)
        if key == last_draw:
            return
        last_draw = key
        status.config(text='●  '+msg, fg=TEAL if displayed else '#a95b0a')
        caption.config(text='上次读数 · 更新中' if held else '当前示数')
        tare.config(text='去皮指示 · 推测' if tared else '')
        number.config(text=value or '—', fg=MINT if value else '#678599')
        unit.config(text=symbol)
        unit_name.config(text={'g': '克', 'oz': '盎司'}.get(symbol, ''))
        if value and (not changes or (value, symbol) != changes[0][1:]):
            changes.appendleft((datetime.now().strftime('%H:%M:%S.%f')[:-3], value, symbol))
            for (ts, item), (when, v, u) in zip(history, changes):
                ts.config(text=when)
                item.config(text=f'{v} {u:>2}')

    def update():
        nonlocal last_stats, last_seen, last_file
        if not worker.is_alive():
            if errors:
                messagebox.showerror('采集已停止', errors[0], parent=root)
            root.destroy()
            return
        now = time.monotonic()
        if snapshots and not stop.is_set():
            state = snapshots.pop()
            last_seen = state['received']
            if now - last_seen < .20:
                render(state['frame'], state['status'], last_seen)
            if now - last_stats >= .5:
                last_stats = now
                stats.config(text=(f"{state['fps']:.1f} 帧/秒     丢包 {state['lost']}"
                                   f"     CRC 错误 {state['bad']}"))
            if state['path'] and last_file != state['path']:
                last_file = state['path']
                files = 'CSV + LCD' if args.raw else 'CSV'
                path.config(text=f'{files}   {last_file.parent.name}/{last_file.name}')
        if last_seen and now - last_seen >= .20 and not stop.is_set():
            render(None, '等待数据', now)
        root.after(4, update)

    tk.Button(bottom, text='停止并保存', command=close, font=(FONT, -13, 'bold'),
              bg=NAVY, fg='white', relief='flat', padx=16, pady=5).pack(side='right')
    root.protocol('WM_DELETE_WINDOW', close)
    worker = threading.Thread(target=work)
    worker.start()
    try:
        root.after(4, update)
        root.mainloop()
    finally:
        stop.set()
        worker.join()
