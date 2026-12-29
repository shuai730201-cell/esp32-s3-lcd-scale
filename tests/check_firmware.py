"""Cross-check the ESP32 decoder against Python on little-endian hosts."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.lcd_stream import Decoder, Packets, ROW, WEIGHT, csv_rows, load_codes, unpack_weight


def samples(source):
    if source.suffix == '.csv':
        yield from csv_rows(source)
        return
    parser = Packets()
    for _, batch, gap in parser.feed(source.read_bytes()):
        if gap:
            raise ValueError(f'{source}: non-contiguous input')
        yield from batch
    if parser.bad or parser.buffer:
        raise ValueError(f'{source}: corrupt or incomplete packets')


def check(program, source):
    data = bytearray()
    expected = []
    decoder = Decoder(load_codes())
    for row in samples(source):
        data.extend(ROW.pack(*row))
        frame = decoder.push(row)
        if frame:
            expected.append(frame)
    result = subprocess.run([program], input=data, capture_output=True, check=True).stdout
    if not data or len(result) != len(expected) * WEIGHT.size:
        raise AssertionError(f'{source}: empty input or mismatched frame count')
    for i, ref in enumerate(expected):
        packet = result[i*WEIGHT.size:(i+1)*WEIGHT.size]
        _, _, _, got = unpack_weight(packet)
        for field in ('time_us', 'cols', 'digits', 'unit', 'value', 'stable_value', 'tare_bit'):
            if getattr(ref, field) != getattr(got, field):
                raise AssertionError((source, i, field, ref, got))
    print(source.name, len(data)//ROW.size, 'rows', len(expected), 'matched frames',
          sum(f.stable_value.startswith('-') for f in expected), 'negative')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures', type=Path, nargs='*', help='Additional continuous .lcd or ADC CSV files')
    args = parser.parse_args()
    examples = ROOT / 'examples'
    if sys.byteorder != 'little':
        parser.error('C++ replay requires a little-endian host')
    with tempfile.TemporaryDirectory() as directory:
        program = Path(directory) / 'replay'
        subprocess.run(['g++', '-std=c++17', '-O2', ROOT/'tests/replay.cpp', '-o', program], check=True)
        for file in [*sorted((examples / 'adc').glob('*.csv')), examples/'modes.lcd', *args.captures]:
            check(program, file)
