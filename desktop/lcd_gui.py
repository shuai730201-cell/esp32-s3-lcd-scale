"""Live thrust meter. All checks are read-only and use confirmed readings."""
from collections import deque
from datetime import datetime
from decimal import Decimal, InvalidOperation
from statistics import median
import math
import os
import subprocess
import sys
import threading
import time

BG = '#0b111b'
PANEL = '#141f2e'
EDGE = '#28384a'
TEXT = '#f2f7ff'
MUTED = '#a2b5cc'
ACCENT = '#58e2c4'
WARN = '#ffb37c'
TITLE = 'MAYATECH 涵道测力计数字化采集与上位机直连改造'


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
        if (self.last and frame.cols[:2] == self.last.cols[:2]
                and frame.unit == self.last.unit and now - self.confirmed_at < .070):
            return self.last, True
        self.clear()
        return None, False


class CheckWindow:
    """Two seconds of device time, collected before the GUI drops old snapshots."""
    def __init__(self):
        self.samples = deque()
        self.mode = None
        self.last = None

    def add(self, frame):
        if frame is None or not frame.unit:
            self.samples.clear()
            self.last = None
            return
        now = frame.time_us
        mode = frame.unit, frame.tare_bit
        if self.mode != mode or self.last is None or not 0 < now-self.last <= 25000:
            self.samples.clear()
        self.last, self.mode = now, mode
        while self.samples and self.samples[0][0] < now-2_000_000:
            self.samples.popleft()
        if frame.stable_value:
            self.samples.append((now, frame.stable_value))

    def snapshot(self):
        if (len(self.samples) < 100 or self.last != self.samples[-1][0]
                or self.last-self.samples[0][0] < 1_950_000):
            return None
        values = [Decimal(v) for _, v in self.samples]
        return self.mode[0], median(values), min(values), max(values), len(values)


def difference(value, ref):
    try:
        expected = Decimal(ref.strip())
        if not expected.is_finite() or expected.copy_abs() > 9999 or expected.as_tuple().exponent < -6:
            raise ValueError
        return f'{value-expected:+f}'
    except (InvalidOperation, ValueError, OverflowError):
        return None


def show(args, acquire):
    import tkinter as tk
    from tkinter import font, messagebox

    root = tk.Tk()
    root.title(TITLE)
    root.geometry('860x610')
    root.minsize(690, 520)
    root.configure(bg=BG)
    families = set(font.families(root))
    cn = next((f for f in ('Noto Sans CJK SC', 'Microsoft YaHei UI', 'PingFang SC',
                           'WenQuanYi Micro Hei', 'Droid Sans Fallback') if f in families), 'sans')
    # Prefer tabular figures without the dotted zero and oversized decimal spacing
    # of a code font. Fall back to a fixed pitch if digits have different widths.
    digits = 'DejaVu Sans'
    probe = font.Font(family=digits, size=-88, weight='bold')
    if len({probe.measure(n) for n in '0123456789'}) != 1:
        digits = 'DejaVu Sans Mono'
    face = lambda size, bold=False: (cn, -size-1, 'bold' if bold else 'normal')
    demo = getattr(args, 'demo', False)
    stop, lock = threading.Event(), threading.Lock()
    snapshots, changes, errors = deque(maxlen=1), deque(maxlen=3), []
    check, readout = CheckWindow(), Readout()
    last_seen, last_refresh = 0, 0
    last_file = None
    focused = False
    zoom = 1.0
    previous = None

    def receive(**state):
        with lock:
            check.add(state['frame'])
            snapshots.append(state)

    def work():
        try:
            acquire(args, stop, receive)
        except Exception as exc:
            errors.append(str(exc))

    def close():
        stop.set()
        status.config(text='正在退出' if demo else '正在保存…', fg=MUTED)

    def toggle(event=None):
        nonlocal focused
        focused = not focused
        root.attributes('-fullscreen', focused)
        focus.config(text='退出全屏  Esc' if focused else '大字全屏  F11')
        if focused:
            lower.pack_forget()
            footer.pack_forget()
        else:
            footer.pack(side='bottom', fill='x', padx=24, pady=18, before=main)
            lower.pack(side='bottom', fill='x', padx=24, pady=(14, 0), before=main)
        root.after_idle(fit)

    def label(parent, text, size=15, color=TEXT, bold=False, numeric=False):
        return tk.Label(parent, text=text, bg=parent['bg'], fg=color, bd=0, padx=0, pady=0,
                        font=(digits if numeric else cn, -size if numeric else -size-1, 'bold' if bold else 'normal'))

    def button(parent, text, command, primary=False, pad=14):
        return tk.Button(parent, text=text, command=command, font=face(14, True),
                         bg=ACCENT if primary else EDGE, fg=BG if primary else TEXT,
                         activebackground='#97f8e2' if primary else '#3a526c',
                         activeforeground=BG if primary else TEXT, bd=0, relief='flat',
                         padx=pad, pady=7, cursor='hand2', highlightthickness=0)

    def open_folder():
        directory = str(args.output.resolve())
        try:
            if sys.platform == 'win32':
                os.startfile(directory)
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', directory])
        except OSError:
            messagebox.showinfo('记录目录', directory, parent=root)

    def inspect():
        with lock:
            snapshot = check.snapshot() if time.monotonic()-last_seen < .20 else None
        if not snapshot:
            messagebox.showinfo('读数核对', '请保持同一单位和负载至少 2 秒，等读数确认后再试。', parent=root)
            return
        symbol, mid, low, high, count = snapshot
        win = tk.Toplevel(root, bg=PANEL)
        win.title('读数核对')
        win.transient(root)
        win.resizable(False, False)
        area = tk.Frame(win, bg=PANEL)
        area.pack(padx=24, pady=20)
        label(area, '最近 2 秒  /  点击时的快照', 17, TEXT, True).pack(anchor='w')
        label(area, f'中位数   {mid} {symbol}', 26, ACCENT, True).pack(anchor='w', pady=8)
        label(area, f'{count} 帧确认值    范围 {low} 至 {high} {symbol}    极差 {high-low} {symbol}',
              14, MUTED).pack(anchor='w')
        label(area, f'同单位参考值（{symbol}）   确认空载时可填 0', 15).pack(anchor='w', pady=(22, 6))
        ref = tk.StringVar()
        entry = tk.Entry(area, textvariable=ref, font=(digits, -21), bg=BG, fg=TEXT,
                         insertbackground=TEXT, relief='flat')
        entry.pack(fill='x', ipady=6)
        result = label(area, '请输入已知参考值', 16, ACCENT, True)
        result.pack(anchor='w', pady=10)

        def compare(*_):
            delta = difference(mid, ref.get())
            result.config(text=(f'中位数 − 参考值   {delta} {symbol}' if delta is not None
                                else '请填写有效的数字'))
        ref.trace_add('write', compare)
        label(area, '仅用于比较，不改读数、零点或 CSV。', 14, MUTED).pack(anchor='w')
        button(area, '完成', win.destroy).pack(anchor='e', pady=(14, 0))
        win.bind('<Escape>', lambda e: win.destroy())
        entry.focus_set()

    head = tk.Frame(root, bg=BG)
    head.pack(fill='x', padx=24, pady=17)
    rotor = tk.Canvas(head, width=38, height=38, bg=BG, highlightthickness=0)
    rotor.pack(side='left', padx=(0, 10))
    for i in range(8):
        angle = i*math.pi/4
        pts = [(19+r*math.cos(angle+a), 19+r*math.sin(angle+a))
               for r, a in ((5, 0), (11, .08), (18, .48), (17, .90), (10, .55), (5, .4))]
        rotor.create_polygon(*pts, fill=ACCENT, smooth=True)
    rotor.create_oval(16, 16, 22, 22, fill=TEXT, outline='')
    label(head, 'MAYATECH', 20, TEXT, True, True).pack(side='left')
    label(head, '涵道测力计', 16, MUTED).pack(side='left', padx=12)
    focus = button(head, '大字全屏  F11', toggle)
    focus.pack(side='right')
    status = label(head, '正在连接', 15, MUTED, True)
    status.pack(side='right', padx=16)

    footer = tk.Frame(root, bg=BG)
    footer.pack(side='bottom', fill='x', padx=24, pady=18)
    button(footer, '结束回放' if demo else '停止并保存', close, True).pack(side='right')
    if not demo:
        button(footer, '记录目录', open_folder).pack(side='right', padx=8)
        button(footer, '读数核对', inspect).pack(side='right')
    path = label(footer, '示例回放  /  不连接串口，不保存数据' if demo else '等待记录', 14, MUTED)
    path.pack(side='left')

    lower = tk.Frame(root, bg=BG)
    lower.pack(side='bottom', fill='x', padx=24, pady=(14, 0))
    lower.columnconfigure((0, 1), weight=1, uniform='panel')

    def table(col, title, names):
        panel = tk.Frame(lower, bg=PANEL)
        panel.grid(row=0, column=col, sticky='ew', padx=(0, 7) if not col else (7, 0))
        label(panel, title, 16, TEXT, True).pack(anchor='w', padx=20, pady=(13, 8))
        tk.Frame(panel, height=1, bg=EDGE).pack(fill='x', padx=20)
        rows = []
        for i, name in enumerate(names):
            row = tk.Frame(panel, bg=PANEL, height=32)
            row.pack_propagate(False)
            row.pack(fill='x', padx=20, pady=(6 if not i else 0, 10 if i == 2 else 0))
            key = label(row, name, 15, MUTED, numeric=not col)
            key.pack(side='left')
            val = label(row, '—', 17, ACCENT if not col and not i else TEXT, True, True)
            val.pack(side='right')
            rows.append((key, val))
        return rows

    history = table(0, '最近变化', ['等待确认读数', '', ''])
    stats = table(1, '回放信息' if demo else '采集状态',
                  ('来源', '播放速度', '写入文件') if demo else ('有效帧率', '丢包', '校验错误'))
    if demo:
        for (_, item), text in zip(stats, ('modes.lcd', '0.25 ×', '—')):
            item.config(text=text)

    main = tk.Frame(root, bg=PANEL, highlightthickness=1, highlightbackground=EDGE)
    main.pack(fill='both', expand=True, padx=24, pady=0)
    top = tk.Frame(main, bg=PANEL)
    top.pack(fill='x', padx=19, pady=(13, 0))
    caption = label(top, '当前示数', 16, ACCENT, True)
    caption.pack(side='left')
    tare = label(top, '', 15, MUTED)
    tare.pack(side='left', padx=16)

    def resize(step):
        nonlocal zoom
        zoom = min(1.5, max(.55, round(zoom + step, 2)))
        fit()

    for title, change in (('A＋', .1), ('A－', -.1)):
        button(top, title, lambda step=change: resize(step), pad=10).pack(side='right', padx=(6, 0))
    canvas = tk.Canvas(main, bg=PANEL, highlightthickness=0)
    canvas.pack(fill='both', expand=True, padx=14, pady=(0, 8))
    large = font.Font(family=digits, weight='bold')
    small = font.Font(family=digits, weight='bold')
    number = canvas.create_text(0, 0, text='—', font=large, fill=MUTED, anchor='w')
    unit = canvas.create_text(0, 0, text='', font=small, fill=ACCENT, anchor='w')
    sizing = None

    def fit(event=None):
        nonlocal sizing
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if min(w, h) < 8:
            return
        value, symbol = (canvas.itemcget(item, 'text') for item in (number, unit))
        key = (w, h, zoom, len(value), value == '—', '.' in value, '−' in value, symbol, focused)
        if sizing == key:
            return
        sizing = key
        size = min(int(h * (.94 if focused else .72) * zoom), int(w * .44))
        # Fit the actual glyph metrics, including a true minus sign and decimal point.
        for _ in range(4):
            large.configure(size=-max(10, size))
            small.configure(size=-max(14, int(size*.36)))
            gap = int(size*.14) if symbol else 0
            total = large.measure(value) + gap + small.measure(symbol)
            factor = min((w-6)/max(1, total), (h-2)/large.metrics('linespace'))
            if factor >= 1:
                break
            size = max(10, int(size*factor))
        x = (w-total)/2
        offset = (large.metrics('ascent') - large.metrics('descent')
                  - small.metrics('ascent') + small.metrics('descent'))/2
        canvas.coords(number, x, h/2)
        canvas.coords(unit, x+large.measure(value)+gap, h/2+offset)

    def render(frame, msg, now):
        nonlocal previous
        displayed, held = readout.accept(frame, now)
        value = displayed.stable_value if displayed else ''
        symbol = displayed.unit if displayed else ''
        tared = displayed and displayed.tare_bit == '1'
        msg = msg.split(' · ')[0]
        if frame and not displayed and not demo:
            msg = '正在确认读数'
        key = msg, value, symbol, tared, held
        if previous == key:
            return
        previous = key
        status.config(text='●  '+msg, fg=ACCENT if displayed or demo else WARN)
        caption.config(text='上次示数 · 更新中' if held else '当前示数', fg=WARN if held else ACCENT)
        tare.config(text='去皮指示（推测）' if tared else '')
        formatted = value.replace('-', '−')
        color = MUTED if not value or held else WARN if value.startswith('-') else TEXT
        canvas.itemconfigure(number, text=formatted or '—', fill=color)
        canvas.itemconfigure(unit, text=symbol, fill=MUTED if held else ACCENT)
        fit()
        if value and (not changes or (value, symbol) != changes[0][1:]):
            when = (f'{frame.time_us/1e6:.3f} s' if demo else datetime.now().strftime('%H:%M:%S.%f')[:-3])
            changes.appendleft((when, value, symbol))
            for (ts, item), (when, v, u) in zip(history, changes):
                ts.config(text=when)
                item.config(text=v.replace('-', '−')+' '+u, fg=WARN if v.startswith('-')
                            else ACCENT if item == history[0][1] else TEXT)

    def update():
        nonlocal last_refresh, last_seen, last_file
        if not worker.is_alive():
            if errors:
                messagebox.showerror('采集已停止', errors[0], parent=root)
            root.destroy()
            return
        now = time.monotonic()
        if snapshots and not stop.is_set():
            with lock:
                state = snapshots.pop()
            last_seen = state['received']
            if now-last_seen < .20:
                render(state['frame'], state['status'], last_seen)
            if not demo and now-last_refresh >= .5:
                last_refresh = now
                for (_, item), text in zip(stats, (f"{state['fps']:.1f} fps", state['lost'], state['bad'])):
                    item.config(text=text, fg=WARN if item != stats[0][1] and text else TEXT)
            if state['path'] and last_file != state['path']:
                last_file = state['path']
                files = 'CSV + LCD' if args.raw else 'CSV'
                path.config(text=f'{files}   {last_file.name}')
        if last_seen and now-last_seen >= .20 and not stop.is_set():
            render(None, '等待数据', now)
        root.after(4, update)

    canvas.bind('<Configure>', fit)
    root.bind('<F11>', toggle)
    root.bind('<Escape>', lambda e: focused and toggle())
    for key, change in (('plus', .1), ('equal', .1), ('minus', -.1)):
        root.bind('<'+key+'>', lambda e, step=change: resize(step))
    root.protocol('WM_DELETE_WINDOW', close)
    worker = threading.Thread(target=work)
    worker.start()
    try:
        root.after(4, update)
        root.mainloop()
    finally:
        stop.set()
        worker.join()
