"""14 路 LCD 连续采集、保存和回放。默认打开实时窗口。"""
import argparse
import csv
from datetime import datetime
from pathlib import Path
import sys
import threading
import time

from .lcd_stream import DEFAULT_MAP, HEADER, BoardStream, Decoder, Packets, csv_rows, load_codes, open_port


def stamp():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


class Recorder:
    """One pair of files per hour. Keep disk failures separate from serial errors."""
    def __init__(self, directory, raw):
        self.directory = directory
        self.raw = raw
        self.table = self.binary = None
        self.hour = None
        self.path = None
        self.last_flush = 0

    def rotate(self):
        now = datetime.now()
        hour = now.strftime('%Y%m%d_%H')
        if hour == self.hour:
            return
        self.close()
        self.path = self.directory / now.strftime('LCD_%Y%m%d_%H%M%S_%f.csv')
        self.table = self.path.open('x', newline='', encoding='utf-8')
        self.writer = csv.writer(self.table)
        self.writer.writerow(['host_time', 'device_us', 'event', 'candidate_low4', 'stable_low4',
                              'SEG1_to_SEG10', 'candidate_value', 'stable_value', 'unit', 'tare_bit',
                              'packet', 'lost_packets', 'crc_errors', 'scan_end_us',
                              'raw_lost', 'invalid_adc_rows'])
        if self.raw:
            self.binary = self.path.with_suffix('.lcd').open('xb')
        self.hour = hour
        print('记录文件', self.path, flush=True)

    def write(self, event, packets, frame=None):
        self.writer.writerow([stamp(), frame.time_us if frame else packets.last_time,
                              event, frame.digits if frame else '', frame.stable if frame else '',
                              frame.key if frame else '', frame.value if frame else '',
                              frame.stable_value if frame else '', frame.unit if frame else '',
                              frame.tare_bit if frame else '', packets.last_seq, packets.lost, packets.bad,
                              frame.end_us if frame else '', packets.raw_lost, packets.invalid])

    def flush(self):
        now = time.monotonic()
        if now - self.last_flush >= 1:
            self.table.flush()
            if self.binary:
                self.binary.flush()
            self.last_flush = now

    def close(self):
        try:
            if self.binary:
                self.binary.close()
        finally:
            if self.table:
                self.table.close()


def acquire(args, stop, notify):
    """Consume each firmware decision as soon as its CRC is available."""
    import serial

    packets = BoardStream()
    recorder = Recorder(args.output, args.raw)
    total = 0
    started = time.monotonic()
    last_status = None

    def publish(status, frame=None, fps=0):
        nonlocal last_status
        if status != last_status:
            print(status, flush=True)
            last_status = status
        notify(status=status, frame=frame, fps=fps, total=total, lost=packets.lost,
               bad=packets.bad, path=recorder.path, received=time.monotonic())

    def running():
        return not stop.is_set() and (not args.seconds or time.monotonic()-started < args.seconds)

    try:
        args.output.mkdir(parents=True, exist_ok=True)
        while running():
            packets.reconnect()
            connected = False
            missing = False
            previous = None
            try:
                with open_port(args.port, args.baud) as port:
                    port.read(12000)
                    port.reset_input_buffer()
                    port.write(b'R' if args.raw else b'D')
                    requested = last_packet = interval = time.monotonic()
                    count = fps = 0
                    while running():
                        data = port.read(1)
                        if data:
                            data += port.read(port.in_waiting)
                        now = time.monotonic()
                        if args.raw and now - requested >= 1:
                            port.write(b'R')
                            requested = now
                        for raw, frame, gap in packets.feed(data):
                            recorder.rotate()
                            if raw:
                                if recorder.binary:
                                    recorder.binary.write(raw)
                                continue
                            last_packet = now
                            if not connected:
                                recorder.write('connected', packets)
                                connected = True
                            if gap:
                                recorder.write(gap, packets)
                                publish('数据中断')
                                previous = None
                            if now - interval >= 1:
                                fps = count / (now - interval)
                                count = 0
                                interval = now
                            if frame is None:
                                if not missing:
                                    recorder.write('no_scan', packets)
                                missing = True
                                previous = None
                                publish('等待测力计开机或扫描信号')
                            else:
                                total += 1
                                count += 1
                                missing = False
                                publish('实时采集', frame, fps)
                                recorder.write('frame', packets, frame)
                                if frame.stable_value and frame.key != previous:
                                    print(stamp(), frame.stable_value, frame.unit,
                                          '去皮位', frame.tare_bit, flush=True)
                                    previous = frame.key
                            recorder.flush()
                        if now - last_packet > 2:
                            raise serial.SerialException('未收到 LCD2 读数，请检查固件或连接')
                        if now - last_packet > 0.25:
                            publish('等待串口数据')
                            previous = None
            except serial.SerialException as exc:
                if connected:
                    recorder.write('disconnected', packets)
                    recorder.table.flush()
                    if recorder.binary:
                        recorder.binary.flush()
                publish(f'串口重连中 · {exc}')
                stop.wait(1)
    finally:
        recorder.close()
        print(f'有效帧 {total}，丢包 {packets.lost}，校验错误 {packets.bad}', flush=True)


def binary_rows(path, decoder):
    packets = Packets()
    with path.open('rb') as f:
        while chunk := f.read(65536):
            for _, rows, gap in packets.feed(chunk):
                if gap:
                    decoder.reset()
                yield from rows
    if packets.bad or packets.lost or packets.buffer:
        print(f'丢包 {packets.lost}，校验错误 {packets.bad}，尾部字节 {len(packets.buffer)}')


def replay(path, codes, export=None, decoded=None):
    decoder = Decoder(codes)
    rows = binary_rows(path, decoder) if path.suffix == '.lcd' else csv_rows(path)
    previous = None
    n = 0
    print(path)
    destination = export or decoded
    output = destination.open('x', newline='', encoding='utf-8') if destination else None
    try:
        if output:
            writer = csv.writer(output)
            writer.writerow(HEADER if export else ['device_us', 'candidate_low4', 'stable_low4',
                                                   'SEG1_to_SEG10', 'candidate_value', 'stable_value', 'unit', 'tare_bit'])
        for row in rows:
            if export:
                writer.writerow(row)
            frame = decoder.push(row)
            if frame:
                if decoded:
                    writer.writerow([frame.time_us, frame.digits, frame.stable, frame.key,
                                     frame.value, frame.stable_value, frame.unit, frame.tare_bit])
                n += 1
                if previous != frame.key:
                    print(f'{frame.time_us/1000:10.1f} ms  候选 {frame.value or frame.digits:>6} {frame.unit:2}  {frame.key}')
                    previous = frame.key
        print(f'有效帧 {n}' if n else '无完整扫描，未输出数字')
    finally:
        if output:
            output.close()


def play_demo(args, stop, notify):
    """Replay the public sample in device time without opening a port or a recorder."""
    source = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
              else Path(__file__).resolve().parents[1]) / 'examples' / 'modes.lcd'
    decoder = Decoder(load_codes())
    frames = [f for row in binary_rows(source, decoder) if (f := decoder.push(row))]
    if not frames:
        raise ValueError('示例缺少完整扫描帧')
    while not stop.is_set():
        start = time.monotonic()
        for frame in frames:
            due = start + (frame.time_us - frames[0].time_us) * 4e-6
            if stop.wait(max(0, due-time.monotonic())):
                return
            notify(status='示例回放', frame=frame, path=None, received=time.monotonic())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    portable = getattr(sys, 'frozen', False)
    folder = Path(sys.executable).resolve().parent if portable else Path('.')
    parser.add_argument('port', nargs='?', help='串口路径，例如 /dev/ttyACM0')
    parser.add_argument('--select-port', action='store_true', help='手动选择串口')
    parser.add_argument('--baud', type=int, default=921600)
    parser.add_argument('--output', type=Path, default=folder / 'recordings')
    parser.add_argument('--codes', type=Path, help='回放时指定段码表')
    raw = parser.add_mutually_exclusive_group()
    raw.add_argument('--raw', action='store_true', help='额外保存全部原始 ADC 到 .lcd')
    raw.add_argument('--no-raw', action='store_false', dest='raw', help='只保存解码 CSV（默认）')
    parser.set_defaults(raw=False)
    parser.add_argument('--cli', action='store_true', help='无窗口运行')
    parser.add_argument('--demo', action='store_true', help='用公开样本循环演示读数窗口，不采集或写入数据')
    parser.add_argument('--seconds', type=float, help='限时采集（秒），默认持续运行')
    parser.add_argument('--replay', type=Path, nargs='+', help='回放旧 ADC CSV 或新 .lcd 文件')
    exports = parser.add_mutually_exclusive_group()
    exports.add_argument('--decoded-csv', type=Path, help='回放单个文件时导出解码 CSV')
    exports.add_argument('--export-csv', type=Path, help='回放单个 .lcd 时导出原始 ADC CSV')
    args = parser.parse_args()
    if args.demo:
        if any((args.port, args.cli, args.select_port, args.raw, args.replay, args.codes,
                args.export_csv, args.decoded_csv, args.seconds is not None)):
            parser.error('--demo 仅用于离线窗口演示，请单独使用')
        from .lcd_gui import show
        show(args, play_demo)
        return
    if args.export_csv and (not args.replay or len(args.replay) != 1 or args.replay[0].suffix != '.lcd'):
        parser.error('--export-csv 需要 --replay 指定单个 .lcd 文件')
    if args.decoded_csv and (not args.replay or len(args.replay) != 1):
        parser.error('--decoded-csv 需要 --replay 指定单个文件')
    if args.codes and not args.replay:
        parser.error('实时段码由板上固件处理，--codes 仅适用于回放')
    if args.replay:
        codes = load_codes(args.codes or DEFAULT_MAP)
        for path in args.replay:
            replay(path, codes, args.export_csv, args.decoded_csv)
        return
    if args.select_port and (args.port or args.cli):
        parser.error('--select-port 仅用于未指定串口的图形模式')
    if args.select_port or (portable and not args.port):
        from .ports import choose_port, detect_s3, usb_ports
        args.port = None if args.select_port else detect_s3(usb_ports())
        if not args.port and not args.cli:
            args.port = choose_port(allow_demo=not args.raw and args.seconds is None)
            if args.port == 'demo':
                from .lcd_gui import show
                args.demo = True
                show(args, play_demo)
                return
            if not args.port:
                return
    args.port = args.port or '/dev/ttyACM0'
    if args.cli:
        acquire(args, threading.Event(), lambda **state: None)
    else:
        from .lcd_gui import show
        show(args, acquire)
