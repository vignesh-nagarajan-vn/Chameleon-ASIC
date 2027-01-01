"""Do the programs send the bytes that list.md says? Only that, and before the exam.

    python3 bytes.py [NAME...]          run each program on the simulated board, and compare
    python3 bytes.py --write [NAME...]  also bytes.json
    python3 bytes.py --check [NAME...]  also fail if bytes.json says something else

Each program runs freely on the board of build.sh, without a debugger. The lines of the
bus are recorded in $B/NAME-SIDE/lines.txt, and read by the same decoder as in
../../real-bugs/judge.py. Then, at the place of the wrong byte (a device, a register and
an index after it), counted from the start of the program:

    before the fix   the nth byte there is the wrong one
    after the fix    the right byte is there as the nth one (or at `instead`), and the
                     wrong one never comes from there on

Nothing else is looked at: no call stack, no line of a driver. bytes.json has for each
recording the number of the byte among all data bytes on the bus, in both directions,
counted from 1.
"""

import json
import os
import pathlib
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / 'breakpoints'))
import bench  # noqa: E402  the chip's host, as ../../wrong-bytes/runs.py uses it
from first import judge  # noqa: E402  for bus()
from fetch import bugs  # noqa: E402

bench.log = lambda text: None
bench.LINEAR = set()

B = pathlib.Path(os.environ.get('B', HERE / 'build'))
CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
RESULTS = HERE / 'bytes.json'
LIMIT = 120_000_000                     # clocks, two seconds
STEPS, NOT_YET = ('started', 'prepared', 'returned'), 0xFFFFFFFF


def run(name, side):
    """Let the program run to its end. Returns what the steps of ../../real-bugs/board.c gave."""
    elf, out = B / ('%s-%s.elf' % (name, side)), B / ('%s-%s' % (name, side))
    out.mkdir(exist_ok=True)
    subprocess.run([CROSS + 'objcopy', '-O', 'binary', elf, out / 'program.bin'], check=True)
    at = {symbol: int(address, 16) for address, _, symbol in (row.split() for row in subprocess.run(
        [CROSS + 'nm', elf], check=True, capture_output=True, text=True).stdout.splitlines())}
    os.environ['DEVICE'] = name         # for the harness. Each run is in a process of its own
    bus = bench.Bus(str(B / 'obj' / 'Vw2c_top'), str(out / 'lines.txt'), '0')   # the chip between the two buses
    bus.history.add = lambda byte: None
    bus.call('l %s' % (out / 'program.bin'))
    said = dict.fromkeys(STEPS, NOT_YET)
    while bus.clock < LIMIT and said['returned'] == NOT_YET and not any(v not in (0, NOT_YET) for v in said.values()):
        bus.call('i 4000')
        bus.drain()                     # the chip's trace, or it would hold the bus
        said = {step: int(bus.call('p %x 1' % at[step]), 16) for step in STEPS}
    bus.call('i 4000')
    bus.sim.stdin.close()
    bus.sim.wait()
    return {step: value - (value >> 31 << 32) for step, value in said.items()}


def look(bug, side, said):
    """One recording against the list."""
    bus = judge.bus(B / ('%s-%s' % (bug['name'], side)) / 'lines.txt')

    def at(place):
        return [(i, value) for i, (write, device, register, index, value) in enumerate(bus, 1)
                if write and [device, register, index] == place]
    here, nth = at(bug['at']), bug.get('nth', 1)
    row = {'values': ['0x%02X' % value for _, value in here], **said}
    there = at(bug['instead']) if 'instead' in bug else here
    if side == 'before':
        row['ok'] = len(here) >= nth and here[nth - 1][1] == bug['wrong']
        row['byte'] = here[nth - 1][0] if len(here) >= nth else None
    else:
        if 'instead' in bug:
            found = [i for i, value in there if value == bug['right']]
            row['instead'] = ['0x%02X' % value for _, value in there]
            row['byte'] = found[0] if found else None
        else:
            row['byte'] = there[nth - 1][0] if len(there) >= nth and there[nth - 1][1] == bug['right'] else None
        row['ok'] = row['byte'] is not None and bug['wrong'] not in [value for _, value in here[nth - 1:]]
    row['bytes'] = len(bus)
    row['ok'] = row['ok'] and said == {'started': 0, 'prepared': 0, 'returned': 0}
    return row


def one(task):
    bug, side = task
    return look(bug, side, run(bug['name'], side))


def main(args):
    names = [a for a in args if not a.startswith('--')]
    chosen = [bug for bug in bugs() if not names or bug['name'] in names]
    tasks = [(bug, side) for bug in chosen for side in ('before', 'after')]
    with ProcessPoolExecutor(int(os.environ.get('JOBS', 2))) as pool:
        rows = list(pool.map(one, tasks))
    results = {}
    for (bug, side), row in zip(tasks, rows):
        results.setdefault(bug['name'], {})[side] = row
        print('%-18s %-6s %-5s byte %s of %d  %s%s  %s' % (
            bug['name'], side, 'ok' if row['ok'] else 'WRONG', row['byte'], row['bytes'], ' '.join(row['values']),
            '  there: ' + ' '.join(row['instead']) if 'instead' in row else '',
            '' if row['ok'] else {k: row[k] for k in ('started', 'prepared', 'returned')}))
    good = sum(all(row['ok'] for row in sides.values()) for sides in results.values())
    print('bytes.py: %d of %d bugs send the bytes of the list' % (good, len(results)))
    saved = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    if '--write' in args:
        RESULTS.write_text('{\n%s\n}\n' % ',\n'.join(
            '"%s": %s' % (k, json.dumps(v)) for k, v in {**saved, **results}.items()))
    if '--check' in args and any(saved.get(name) != sides for name, sides in results.items()):
        raise SystemExit('bytes.py: bytes.json says something else')
    if good != len(results):
        raise SystemExit(1)


if __name__ == '__main__':
    main(sys.argv[1:])
