"""Programs with a bug that others made, and the repair in the wire instead of in the program.

    python3 demos/live-repair/products.py old|new [NAME...] [--save]

old: the bugs of demos/real-bugs, with which I made this. new: those of demos/author/exam.
Each program runs three times on the simulated board: with the bug, with the bug and the
chip's repair, and with the repaired driver. The file with the bug is not changed by one bit.
The repair is always the same rule: at the place of the wrong byte, the wrong value becomes
the right one. Then the host is cut off: from the first clock of the program on, nothing goes
over the chip's SPI.

sigrok reads the device's side of the bus. For each place that the driver writes (a device, a
register and an index), the last byte there is what the device is left with.

  place      the device is left with the right value at the place of the bug
  settings   every place is left with the same value as with the repaired driver
  bytes      all bytes on the bus are the same as with the repaired driver, reads too
"""

import json
import os
import pathlib
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
DEMOS = HERE.parent
sys.path[:0] = [str(HERE), str(DEMOS / 'breakpoints')]
import bench                    # noqa: E402  the chip's host
import repair                   # noqa: E402
import tomllib                  # noqa: E402

sys.path.insert(0, str(DEMOS / 'real-bugs'))
import judge                    # noqa: E402  sigrok on the device's side. demos/breakpoints has a judge.py too

bench.log = lambda text: None
bench.LINEAR = set()
CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
LISTS = {'old': DEMOS / 'real-bugs', 'new': DEMOS / 'author/exam'}
LIMIT, NOT_YET = 120_000_000, 0xFFFFFFFF
STEPS = 'started', 'prepared', 'returned'


def bugs(which):
    return tomllib.loads((LISTS[which] / 'bugs.toml').read_text())['bug']


def run(which, bug, side, fix):
    folder = LISTS[which] / 'build'
    elf, out = folder / ('%s-%s.elf' % (bug['name'], side)), HERE / 'build' / ('%s-%s%s' % (bug['name'], side, '-wire' * fix))
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([CROSS + 'objcopy', '-O', 'binary', elf, out / 'program.bin'], check=True)
    at = {symbol: int(address, 16) for address, _, symbol in (row.split() for row in subprocess.run(
        [CROSS + 'nm', elf], check=True, capture_output=True, text=True).stdout.splitlines())}
    os.environ['DEVICE'] = bug['name']
    bus = bench.Bus(str(folder / 'obj/Vw2c_top'), str(out / 'lines.txt'), '0')
    repair.quiet(bus)
    if fix:
        device, register, index = bug['at']
        repair.install(bus, 0, (device, register, False, index), repair.instead_of(bug['wrong'], bug['right']))
    bus.call('l %s' % (out / 'program.bin'))

    def cut_off(*_):
        raise AssertionError('the host is not needed any more')
    bus.write = bus.read = cut_off
    said = {}
    while bus.clock < LIMIT and said.get('returned', NOT_YET) == NOT_YET and not any(v not in (0, NOT_YET) for v in said.values()):
        bus.call('i 4000')
        said = {step: int(bus.call('p %x 1' % at[step]), 16) for step in STEPS}
    clocks = bus.clock
    bus.call('i 4000')
    bus.sim.stdin.close()
    bus.sim.wait()
    return judge.bus(out / 'lines.txt'), clocks, all(v == 0 for v in said.values())


def left(bus):
    """What each place is left with."""
    return {tuple(place): value for write, *place, value in bus if write}


def one(task):
    which, bug = task
    bad, slow, _ = run(which, bug, 'before', False)
    good, _, _ = run(which, bug, 'after', False)
    wire, clocks, ended = run(which, bug, 'before', True)
    at = tuple(bug['at'])
    row = dict(name=bug['name'], other_place='instead' in bug, no_wrong_byte=left(bad).get(at) is None,
               place='instead' not in bug and left(good).get(at) is not None and left(wire).get(at) == left(good).get(at), bug_shows=left(bad) != left(good),
               settings=left(wire) == left(good), bytes=wire == good, ended=ended, clocks=[slow, clocks], count=[len(bad), len(wire), len(good)])
    if not row['settings']:
        row['different'] = {'0x%02X register 0x%02X byte %d' % p: [left(x).get(p) for x in (bad, wire, good)]
                            for p in sorted(left(wire).keys() | left(good).keys()) if left(wire).get(p) != left(good).get(p)}
    return row


def main(which, *args):
    names = [a for a in args if a != '--save']
    tasks = [(which, bug) for bug in bugs(which) if not names or bug['name'] in names]
    rows = []
    with ProcessPoolExecutor(int(os.environ.get('JOBS', 2))) as pool:
        for row in pool.map(one, tasks):
            rows.append(row)
            print('%-20s place %-5s settings %-5s bytes %-5s %s' % (row['name'], row['place'], row['settings'], row['bytes'],
                                                                     row.get('different', '')), flush=True)
    print('%d programs: place %d, settings %d, all bytes %d. In %d the fix sends the byte to another place' % (
        len(rows), *(sum(r[k] for r in rows) for k in ('place', 'settings', 'bytes', 'other_place'))))
    if '--save' in args:
        (HERE / ('products-%s.json' % which)).write_text(json.dumps(rows, indent=1) + '\n')


if __name__ == '__main__':
    main(*sys.argv[1:])
