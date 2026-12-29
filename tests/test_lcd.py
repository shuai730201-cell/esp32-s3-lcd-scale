"""Offline regression tests. No serial port required."""
import csv
from itertools import groupby
from pathlib import Path
import struct
import unittest
import zlib

from desktop.lcd_stream import BoardStream, WEIGHT, Decoder, Frame, Packets, ROW, SIZE, candidate, csv_rows, load_codes

EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
ADC = EXAMPLES / 'adc'


def frames(rows):
    decoder = Decoder(load_codes())
    return [f for row in rows if (f := decoder.push(row))]


def packet(seq, start):
    body = b'LCD1' + struct.pack('<I', seq)
    for n in range(8):
        body += ROW.pack(start + n * 700, *([n] * 14))
    return body + struct.pack('<I', zlib.crc32(body))


class TransportTests(unittest.TestCase):
    def test_resync_crc_and_gap(self):
        bad = bytearray(packet(2, 6000))
        bad[88] ^= 1
        data = b'boot log\n' + packet(1, 0) + bad + packet(3, 12000)
        self.assertEqual(SIZE, 300)
        parser = Packets()
        parsed = [p for i in range(0, len(data), 7) for p in parser.feed(data[i:i+7])]
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[1][1][7], (16900,) + (7,)*14)
        self.assertEqual(parsed[1][2], 'lost_1')
        self.assertEqual((parser.lost, parser.bad), (1, 1))

    def test_wrap_and_reboot(self):
        parser = Packets()
        gaps = [gap for _, _, gap in parser.feed(
            packet(0xffffffff, 50000) + packet(0, 56000) + packet(0, 100))]
        self.assertEqual(gaps, [None, None, 'reset'])
        self.assertEqual(parser.lost, 0)


class LiveTests(unittest.TestCase):
    @staticmethod
    def weight(seq, start, flags=23):
        body = WEIGHT.pack(b'LCD2', seq, start, start+14500,
                           bytes([4,4,0,0,0,0,11,15,13,10]), b'  05', b'o', flags, -5, 0, 0)
        return body[:-4] + struct.pack('<I', zlib.crc32(body[:-4]))

    def test_compact_and_raw(self):
        parser = BoardStream()
        raw = packet(13, 0)
        damaged = bytearray(self.weight(2, 22000))
        damaged[33] ^= 1
        stream = b'boot' + self.weight(1, 4000) + raw + damaged + self.weight(3, 39000, 0)
        items = [p for i in range(0, len(stream), 3) for p in parser.feed(stream[i:i+3])]
        self.assertEqual(len(items), 3)
        self.assertEqual((items[0][1].stable_value, items[0][1].unit), ('-0.5', 'oz'))
        self.assertEqual(items[1][0], raw)
        self.assertEqual(items[2], (None, None, 'lost_1'))
        self.assertEqual((parser.lost, parser.bad), (1, 1))

    def test_no_carry_between_modes(self):
        from desktop.lcd_gui import Readout
        screen = Readout()
        cols = tuple('0000 1000 0000 0000 0000 0000 0000 0000 1011 1110'.split())
        first = Frame(1, cols, '0', '0')
        pending = Frame(2, cols, '?', '')
        screen.accept(first, 0)
        self.assertEqual(screen.accept(pending, .016), (first, True))
        self.assertEqual(screen.accept(pending, .080), (None, False))
        for changed in [('0100','1000'), ('0000','0100'), ('0010','1000')]:
            screen.accept(first, 1)
            self.assertEqual(screen.accept(Frame(3, changed+cols[2:], '0', ''), 1.016), (None, False))
        screen.accept(first, 2)
        self.assertEqual(screen.accept(None, 2.001), (None, False))

    def test_common_mode(self):
        rows = list(csv_rows(ADC / 'changing.csv'))
        offset = [(t, *(min(4095, n+550) for n in adc)) for t, *adc in rows]
        self.assertEqual(frames(rows), frames(offset))
        self.assertFalse(frames([(i*250,)+((i*77)%4096,)*14 for i in range(500)]))


class DecodeTests(unittest.TestCase):
    def test_captures(self):
        for name, count, values in (
            ('no_signal', 0, []), ('incomplete', 0, []), ('zero', 21, ['0']),
            ('changing', 20, ['1700', '1798', '1879'])
        ):
            with self.subTest(name=name):
                decoded = frames(csv_rows(ADC / f'{name}.csv'))
                self.assertEqual(len(decoded), count)
                self.assertEqual([k for k, _ in groupby(f.stable for f in decoded if f.stable)], values)
                if decoded:
                    self.assertEqual(decoded[0].stable, '')
                    self.assertEqual(decoded[1].stable, values[0])

    def test_reject_wrong_polarity_and_missing_phase(self):
        rows = list(csv_rows(ADC / 'zero.csv'))[2:24]
        self.assertEqual(len(frames(rows)), 1)
        self.assertEqual(frames(rows[:3] + rows[6:]), [])
        # Force SEG1 on only during COM1 negative.
        for i in (3, 4):
            rows[i] = rows[i][:5] + (3800,) + rows[i][6:]
        self.assertEqual(frames(rows), [])

    def test_unit_switch_and_sign(self):
        for bits, value, unit in (
            ('0000 1000 0111 1100 1111 1010 0111 1100 1111 1110', '2628', 'g'),
            ('0000 0100 0000 0000 1101 1110 0111 1101 0000 1110', '92.7', 'oz'),
            ('0110 0100 0000 0000 0000 0000 1011 1111 1101 1010', '-0.5', 'oz'),
            ('0000 1100 0000 0000 0000 0000 1011 1111 1101 1010', '', ''),
        ):
            cols = tuple(bits.split())
            digits = candidate(cols, load_codes())
            frame = Frame(0, cols, digits, digits)
            self.assertEqual((frame.stable_value, frame.unit), (value, unit))

    def test_recorded_mode_change(self):
        parser = Packets()
        data = (EXAMPLES / 'modes.lcd').read_bytes()
        decoded = frames(row for _, rows, _ in parser.feed(data) for row in rows)
        self.assertEqual((parser.bad, parser.lost, len(parser.buffer)), (0, 0, 0))
        self.assertEqual(len(decoded), 202)
        with (EXAMPLES / 'decoded.csv').open(newline='', encoding='utf-8') as f:
            expected = list(csv.reader(f))[1:]
        self.assertEqual(expected, [
            [str(f.time_us), f.digits, f.stable, f.key, f.value, f.stable_value, f.unit, f.tare_bit]
            for f in decoded
        ])
        stable = [(f.stable_value, f.unit) for f in decoded if f.stable_value]
        self.assertIn(('-0.5', 'oz'), stable)
        self.assertIn((('31.6', 'oz'), ('896', 'g')), list(zip(stable, stable[1:])))
        self.assertTrue(all(not f.stable_value for f in decoded if '?' in f.digits))


class ReadoutTests(unittest.TestCase):
    def test_hold_expires_and_never_crosses_modes(self):
        from desktop.lcd_gui import Readout
        from types import SimpleNamespace as Obj
        view = Readout()
        valid = Obj(stable_value='0', cols=('0010', '1000'), unit='g')
        pending = Obj(stable_value='', cols=valid.cols, unit='g')
        self.assertEqual(view.accept(valid, 0), (valid, False))
        self.assertEqual(view.accept(pending, .05), (valid, True))
        self.assertEqual(view.accept(pending, .071), (None, False))
        for cols, unit in [(('0110', '1000'), 'g'), (('0010', '0100'), 'oz')]:
            view.accept(valid, 1)
            self.assertEqual(view.accept(Obj(stable_value='', cols=cols, unit=unit), 1.01), (None, False))

    def test_reference_window(self):
        from decimal import Decimal
        from types import SimpleNamespace as Obj
        from desktop.lcd_gui import CheckWindow, difference
        check = CheckWindow()
        def add(i, value='9', unit='g', tare='0'):
            check.add(Obj(time_us=i*16580, stable_value=value, unit=unit, tare_bit=tare))
        for i in range(120):
            add(i, '10' if i == 77 else '9')
        self.assertEqual(check.snapshot(), ('g', Decimal(9), Decimal(9), Decimal(10), 120))
        self.assertEqual(difference(Decimal('9'), '0'), '+9')
        self.assertEqual(difference(Decimal('-0.5'), '0.1'), '-0.6')
        for bad in ['NaN', 'Inf', 'abc', '', '2e99999']:
            self.assertIsNone(difference(Decimal('9'), bad))
        add(120, '')
        self.assertIsNone(check.snapshot())
        add(121, unit='oz')
        self.assertIsNone(check.snapshot())
        add(122, unit='oz', tare='1')
        self.assertEqual(len(check.samples), 1)
        add(125, unit='oz', tare='1')
        self.assertEqual(len(check.samples), 1)
        check.add(None)
        self.assertIsNone(check.snapshot())


if __name__ == '__main__':
    unittest.main()
