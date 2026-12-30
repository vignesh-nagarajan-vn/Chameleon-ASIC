#!/usr/bin/env python3
"""Plays recorded pins into the routed netlist of the frozen layout and keeps every net that switched.

    replay.py build DATA                        DATA/netlist.v and the cell models of the PDK, once
    replay.py run DATA RECORDING FROM TO OUT    OUT.vcd: all nets, clocks FROM to TO of the recording

RECORDING is a file of record.py (.txt), or one of playground/recordings (.rec), whose clocks start 6
after the reset. The outputs have to be the recorded ones in every clock, or there is no VCD.
DATA is the branch live-die-data (fetch.sh), unpacked. IVERILOG_BIN names a folder with Icarus 13:
Icarus 12 does not drive the delayed clocks of the PDK's flip-flops."""
import gzip
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / 'playground'))
from recording import SKIP, START  # noqa: E402

PDK = 'https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/{}/ihp-sg13cmos5l/libs.ref/'
MODELS = ('sg13cmos5l_stdcell/verilog/sg13cmos5l_udp.v', 'sg13cmos5l_stdcell/verilog/sg13cmos5l_stdcell.v')
RESET = 10


def tool(name):
    return str(Path(os.environ['IVERILOG_BIN']) / name) if 'IVERILOG_BIN' in os.environ else name


def build(data):
    version = next(l.split()[1] for l in (data / 'source.txt').read_text().splitlines() if l.startswith('pdk'))
    for path in MODELS:
        if not (data / Path(path).name).exists():
            with urllib.request.urlopen(PDK.format(version) + path) as r:
                (data / Path(path).name).write_bytes(r.read())
    memory = sorted((ROOT / 'test/sram_model').glob('*.v'))
    for name, chip in (('netlist', [data / 'netlist.v', *(data / Path(p).name for p in MODELS)]), ('rtl', [ROOT / 'src/chameleon.v'])):
        subprocess.run([tool('iverilog'), '-g2012', '-DFUNCTIONAL', '-DSIM', '-o', data / f'{name}.vvp', '-s', 'replay', HERE / 'replay.v',
                        *chip, *memory], check=True)


def rec_rows(path):
    """[(rst_n, ui, uio, uio_out, uio_oe, uo, which bits of uo count)] of a file of playground/recording.py."""
    raw, k = gzip.decompress(path.read_bytes()), 0
    now = list(START)                                     # ui, uio, uo, uio_out, uio_oe, unknown
    rows = [(0, 128, 0, 0, 0, 0, 0)] * RESET + [(1, 128, 0, 0, 0, 0, 0)] * SKIP
    while k < len(raw):
        gap = shift = 0
        while True:
            gap |= (raw[k] & 127) << shift
            shift, k = shift + 7, k + 1
            if raw[k - 1] < 128:
                break
        rows += [(1, now[0], now[1], now[3], now[4], now[2], 255 ^ now[5])] * gap
        mask, k = raw[k], k + 1
        for bit in range(6):
            if mask >> bit & 1:
                now[bit], k = raw[k], k + 1
    return rows


def txt_rows(path):
    rows = []
    for line in path.read_text().split():                 # rst_n ui uio uio_out uio_oe, then uo in binary
        uo, x = line[9:], sum((c in '01') << (7 - k) for k, c in enumerate(line[9:]))
        hexes = [int(line[k:k + 2].replace('x', '0').replace('z', '0').replace('X', '0'), 16) for k in (1, 3, 5, 7)]
        rows.append((int(line[0]), *hexes, int(''.join(c if c in '01' else '0' for c in uo), 2), x))
    return rows


def rows_of(path):
    path = Path(path)
    return rec_rows(path) if path.suffix == '.rec' else txt_rows(path)


def run(data, recording, first, last, out, chip='netlist'):
    rows = rows_of(recording)
    last = min(last, len(rows) - 2)
    feed = Path(f'{out}.hex')
    feed.write_text('\n'.join('%x%02x%02x%02x%02x%02x%02x' % r for r in rows[:last + 2]))
    text = subprocess.run([tool('vvp'), data / f'{chip}.vvp', f'+rows={feed}', f'+last={last + 2}', f'+from={first}', f'+to={last}',
                           f'+vcd={out}.vcd'], capture_output=True, text=True, check=True).stdout
    feed.unlink()
    if ', 0 wrong' not in text:
        Path(f'{out}.vcd').unlink(missing_ok=True)
        raise SystemExit(f'{recording}: the {chip} does not answer as recorded\n{text}')
    return next(line for line in text.splitlines() if ' wrong' in line)


if __name__ == '__main__':
    if sys.argv[1] == 'build':
        build(Path(sys.argv[2]))
    else:
        print(run(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]))
