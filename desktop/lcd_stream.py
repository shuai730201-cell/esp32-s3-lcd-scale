"""LCD1 binary transport, phase verification and LCD matrix decoding."""
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import struct
import zlib

MAGIC = b'LCD1'
ROW = struct.Struct('<Q14H')
SIZE = 8 + 8 * ROW.size + 4
HEADER = ['time_us'] + [f'CH{i}' for i in range(1, 15)]
DEFAULT_MAP = Path(__file__).with_name('digits.json')


def open_port(port, baud=921600):
    import serial
    return serial.Serial(port, baud, timeout=0.1, exclusive=True)


class Packets:
    """Recover packet boundaries even after partial reads and resets."""
    def __init__(self):
        self.buffer = bytearray()
        self.bad = 0
        self.lost = 0
        self.last_seq = None
        self.last_time = None

    def feed(self, data):
        self.buffer.extend(data)
        while len(self.buffer) >= SIZE:
            start = self.buffer.find(MAGIC)
            if start < 0:
                del self.buffer[:-3]
                return
            del self.buffer[:start]
            if len(self.buffer) < SIZE:
                return
            packet = bytes(self.buffer[:SIZE])
            if zlib.crc32(packet[:-4]) != int.from_bytes(packet[-4:], 'little'):
                self.bad += 1
                del self.buffer[0]
                continue
            del self.buffer[:SIZE]
            seq = int.from_bytes(packet[4:8], 'little')
            rows = list(ROW.iter_unpack(packet[8:-4]))
            gap = None
            if self.last_seq is not None:
                missing = (seq - self.last_seq - 1) & 0xffffffff
                if rows[0][0] <= self.last_time or missing > 0x7fffffff:
                    gap = 'reset'
                elif missing:
                    self.lost += missing
                    gap = f'lost_{missing}'
            self.last_seq = seq
            self.last_time = rows[-1][0]
            yield packet, rows, gap


def load_codes(path=DEFAULT_MAP):
    with open(path, encoding='utf-8') as f:
        codes = json.load(f)
    if not isinstance(codes, dict) or any(
        len(k) != 8 or set(k) - set('01') or not isinstance(v, str)
        or len(v) != 1 or v not in ' 0123456789-' for k, v in codes.items()
    ):
        raise ValueError('段码表应为 8 位二进制字符串到单个数字、空格或负号的映射')
    return codes


def candidate(cols, codes):
    # SEG8/COM4 toggles with the second unit across every tens digit.
    numeric = list(cols)
    numeric[7] = numeric[7][:3] + '0'
    digits = ''.join(codes.get(numeric[j] + numeric[j+1], '?') for j in (2, 4, 6, 8))
    return digits.lstrip().replace(' ', '?') or '?'


def phase(row):
    """Match the S3 decoder. Cancel common-mode drift against the idle COMs."""
    com = row[1:5]
    if any(n < 0 or n > 4095 for n in row[1:]):
        return None
    low, high = min(com), max(com)
    if high - low < 1700:
        return None
    negative = sum(com) > 2 * (low + high)
    selected = com.index(low if negative else high)
    base = (sum(com) - com[selected]) // 3
    if not ((1550 <= base <= 3200) if negative else (400 <= base <= 2050)):
        return None
    if any(i != selected and abs(n - base) > 260 for i, n in enumerate(com)):
        return None
    bits = []
    for n in row[5:]:
        delta = base - n if negative else n - base
        if not (-1900 <= delta <= -620 or 620 <= delta <= 1850):
            return None
        bits.append('1' if delta < 0 else '0')
    return selected * 2 + negative, ''.join(bits)


@dataclass(frozen=True)
class Frame:
    time_us: int
    cols: tuple
    digits: str
    stable: str

    @property
    def unit(self):
        # Observed switches: 2628 -> 92.7, 31.6 -> 896. Inferred units.
        return {('1000', '0'): 'g', ('0100', '1'): 'oz'}.get((self.cols[1], self.cols[7][3]), '')

    @property
    def tare_bit(self):
        # Changed just before both observed zero operations.
        return self.cols[0][2]

    @property
    def value(self):
        if not self.digits.isdigit() or not self.unit or self.cols[0] not in ('0000', '0100', '0010', '0110'):
            return ''
        text = self.digits
        if self.cols[7][3] == '1':
            text = (text[:-1] or '0') + '.' + text[-1]
        return ('-' if self.cols[0][1] == '1' else '') + text

    @property
    def stable_value(self):
        return self.value if self.stable else ''

    @property
    def key(self):
        return ' '.join(self.cols)


class Decoder:
    """Require all eight alternating phases in one scan, with matching bits."""
    def __init__(self, codes):
        self.codes = codes
        self.reset()

    def reset(self):
        self.previous = None
        self._clear_scan()

    def _clear_scan(self):
        self.parts = []
        self.start = None

    def push(self, row):
        item = phase(row)
        if item is None:
            return
        index, bits = item
        t = row[0]
        if self.parts and not 0 <= t - self.start <= 17500:
            self._clear_scan()
        if self.parts and index == len(self.parts) - 1:
            # The last row of a plateau may already sample the next SEG.
            # Keep the earliest legal row and check it against opposite polarity.
            return
        if index == 0:
            self.start = t
            self.parts = [bits]
            return
        if index != len(self.parts) or (index % 2 and bits != self.parts[-1]):
            self._clear_scan()
            return
        self.parts.append(bits)
        if index == 7:
            start, parts = self.start, self.parts
            previous = self.previous
            self._clear_scan()
            if 12500 <= t - start <= 16500:
                cols = tuple(''.join(col) for col in zip(*parts[::2]))
                digits = candidate(cols, self.codes)
                stable = ''
                if previous and previous[1] == cols and 14000 <= start - previous[0] <= 19000:
                    if '?' not in digits:
                        stable = digits
                self.previous = (start, cols)
                return Frame(start, cols, digits, stable)


def csv_rows(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        if next(reader, None) != HEADER:
            raise ValueError(f'{path} 需要 time_us,CH1,...,CH14 原始采样表头')
        for i, fields in enumerate(reader, 2):
            row = tuple(map(int, fields))
            if len(row) != 15 or row[0] < 0 or not all(0 <= n <= 4095 for n in row[1:]):
                raise ValueError(f'{path} 第 {i} 行 ADC 数据异常')
            yield row


WEIGHT = struct.Struct('<4sIQQ10s4scBhHI')


@dataclass(frozen=True)
class BoardFrame(Frame):
    # The PC formats the signed integer already decoded by the S3.
    end_us: int
    source_unit: str
    source_value: str
    source_tare: str

    @property
    def unit(self):
        return self.source_unit

    @property
    def value(self):
        return self.source_value

    @property
    def tare_bit(self):
        return self.source_tare


def unpack_weight(packet):
    _, seq, start, end, cols, digits, unit, flags, value, invalid, _ = WEIGHT.unpack(packet)
    if not flags & 16:
        return seq, end, invalid, None
    digits = digits.decode('ascii').lstrip() or '?'
    unit = {b'g': 'g', b'o': 'oz'}.get(unit, '')
    text = ''
    if flags & 1 and unit:
        magnitude = abs(value)
        text = str(magnitude) if unit == 'g' else f'{magnitude//10}.{magnitude%10}'
        if flags & 4:
            text = '-' + text
    frame = BoardFrame(start, tuple(f'{n:04b}' for n in cols), digits,
                       digits if flags & 2 else '', end, unit, text, '1' if flags & 8 else '0')
    return seq, end, invalid, frame


class BoardStream:
    """Multiplexed LCD2 readings and optional LCD1 raw samples."""
    def __init__(self):
        self.buffer = bytearray()
        self.bad = self.lost = self.invalid = self.raw_lost = 0
        self.reconnect()

    def reconnect(self):
        self.buffer.clear()
        self.last_seq = self.last_time = self.raw_seq = None

    def feed(self, data):
        self.buffer.extend(data)
        while len(self.buffer) >= 4:
            i = self.buffer.find(b'LCD')
            if i < 0:
                del self.buffer[:-2]
                return
            del self.buffer[:i]
            if len(self.buffer) < 4:
                return
            kind = self.buffer[3]
            if kind not in b'12':
                del self.buffer[0]
                continue
            raw = kind == ord('1')
            length = SIZE if raw else WEIGHT.size
            if len(self.buffer) < length:
                return
            packet = bytes(self.buffer[:length])
            if zlib.crc32(packet[:-4]) != int.from_bytes(packet[-4:], 'little'):
                self.bad += 1
                del self.buffer[0]
                continue
            del self.buffer[:length]
            if raw:
                seq = int.from_bytes(packet[4:8], 'little')
                if self.raw_seq is not None:
                    delta = (seq - self.raw_seq - 1) & 0xffffffff
                    if delta < 0x80000000:
                        self.raw_lost += delta
                self.raw_seq = seq
                yield packet, None, None
                continue
            seq, end, self.invalid, frame = unpack_weight(packet)
            gap = None
            if self.last_seq is not None:
                missing = (seq - self.last_seq - 1) & 0xffffffff
                if end <= self.last_time or missing > 0x7fffffff:
                    gap = 'reset'
                elif missing:
                    gap = f'lost_{missing}'
                    self.lost += missing
            self.last_seq, self.last_time = seq, end
            yield None, frame, gap
