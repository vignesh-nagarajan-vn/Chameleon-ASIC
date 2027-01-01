"""Does the wrong byte go over the bus? Before any reader starts, and without looking at a line.

    python3 bytes.py [CASE...]          runs each program freely, and compares with truth.toml
    python3 bytes.py --bus CASE         prints all bytes of its bus

The recording is $B/CASE/lines.txt, and it is read by the decoder of ../real-bugs/judge.py.
Each program runs twice, and has to send the same both times.
"""

import os
import pathlib
import subprocess
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
for folder in 'author/exam', 'breakpoints':
    sys.path.insert(0, str(HERE.parent / folder))
import bench  # noqa: E402
from first import judge  # noqa: E402

bench.log = lambda text: None
bench.LINEAR = set()
B = pathlib.Path(os.environ.get('B', HERE / 'build'))
CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
LIMIT = 30_000_000                      # clocks


def cases():
    return {case['name']: case for case in tomllib.loads((HERE / 'truth.toml').read_text()).get('case', [])}


def run(name):
    """[(written?, device, register, index, value)] of one run from reset to finished()."""
    place = B / name
    elf = place / 'program.elf'
    subprocess.run([CROSS + 'objcopy', '-O', 'binary', elf, place / 'program.bin'], check=True)
    symbols = subprocess.run([CROSS + 'nm', elf], check=True, capture_output=True, text=True).stdout
    ended = next(int(row.split()[0], 16) for row in symbols.splitlines() if row.endswith(' ended'))
    os.environ['DEVICE'] = name
    bus = bench.Bus(str(B / 'obj/Vw2c_top'), str(place / 'lines.txt'), '0')
    bus.history.add = lambda byte: None
    bus.call('l %s' % (place / 'program.bin'))
    said = 0xFFFFFFFF
    while bus.clock < LIMIT and said == 0xFFFFFFFF:
        bus.call('i 4000')
        bus.drain()
        said = int(bus.call('p %x 1' % ended), 16)
    clock = bus.clock
    bus.call('i 4000')
    bus.sim.stdin.close()
    bus.sim.wait()
    return judge.bus(place / 'lines.txt'), said, clock


def main(arguments):
    if arguments[:1] == ['--bus']:
        rows, said, clock = run(arguments[1])
        for n, (write, device, register, index, value) in enumerate(rows, 1):
            print('%4d %s 0x%02X %s+%d 0x%02X' % (n, 'W' if write else 'r', device, register if register is None else '0x%02X' % register, index, value))
        print('app() gave %d after %d clocks' % (said, clock))
        return True
    good = True
    for name, case in cases().items():
        if arguments and name not in arguments:
            continue
        rows, said, clock = run(name)
        there = [n for n, row in enumerate(rows, 1) if row[:4] == (True, *case['at'])]
        ok = said == 0 and len(there) >= case['nth'] and rows[there[case['nth'] - 1] - 1][4] == case['wrong'] \
            and there[case['nth'] - 1] == case['byte'] and run(name)[0] == rows
        good &= ok
        print('%-8s %-5s byte %d of %d is 0x%02X, where 0x%02X belongs. %d clocks' % (
            name, 'ok' if ok else 'WRONG', case['byte'], len(rows), case['wrong'], case['right'], clock))
    return good


if __name__ == '__main__':
    sys.exit(not main(sys.argv[1:]))
