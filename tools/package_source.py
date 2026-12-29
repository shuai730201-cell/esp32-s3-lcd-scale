"""Package only reviewed source files. No Git checkout or third-party modules required."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = """
.gitignore
LICENSE
README.md
requirements.txt
lcd_live.py
view.py
desktop/__init__.py
desktop/app.py
desktop/digits.json
desktop/lcd_gui.py
desktop/lcd_stream.py
desktop/ports.py
desktop/requirements-waveform.txt
desktop/waveform.py
docs/hardware.md
docs/decoding.md
docs/data.md
docs/development.md
docs/reader.png
docs/negative.png
实物.jpg
docs/scope/README.md
examples/README.md
examples/adc/changing.csv
examples/adc/incomplete.csv
examples/adc/no_signal.csv
examples/adc/zero.csv
examples/decoded.csv
examples/modes.lcd
firmware/LCD_S3/LCD_S3.ino
firmware/LCD_S3/lcd_decoder.h
tests/__init__.py
tests/check_firmware.py
tests/replay.cpp
tests/test_lcd.py
tools/package_source.py
""".split() + [f"docs/scope/{pin}.jpg" for pin in range(1, 15)]


def main():
    for name in FILES:
        source = ROOT / name
        if not source.is_file() or source.resolve() != source:
            raise SystemExit(f'Missing or symlinked release file: {name}')
    archive = ROOT / 'dist' / 'LCD_S3.zip'
    archive.parent.mkdir(exist_ok=True)
    temp = archive.with_suffix('.zip.tmp')
    with ZipFile(temp, 'w', compression=ZIP_DEFLATED) as out:
        for name in FILES:
            out.write(ROOT / name, 'LCD_S3/' + name)
    with ZipFile(temp) as package:
        bad = package.testzip()
        if bad:
            raise SystemExit(f'CRC error: {bad}')
    temp.replace(archive)
    print(f'{archive.name} · {len(FILES)} files · {archive.stat().st_size:,} bytes')


if __name__ == '__main__':
    main()
