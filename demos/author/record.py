"""Records a program on the simulated board, without a debugger.

    python3 demos/author/record.py HARNESS DEVICE PROGRAM.elf FOLDER

The chip sits in the middle of the bus, as in demos/wire-to-code, with its breakpoint
program and no breakpoint: it passes every byte on and reports it. Nobody halts the
processor, and JTAG is not used. Writes lines.txt (the levels of the wires) and
trace.json (what the chip reported) into FOLDER.
"""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
# Two files of the demos are called bench.py, and the second one imports the first by that name
spec = importlib.util.spec_from_file_location('board_bench', HERE.parent / 'wire-to-code' / 'bench.py')
sys.path.insert(0, str(HERE.parent / 'wire-to-code'))
sys.path.insert(0, str(HERE.parent / 'breakpoints'))
board_bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board_bench)

CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')
QUIET = int(os.environ.get('QUIET', 600_000))     # clocks without a byte: the program is done (10 ms)


class Listener(board_bench.Bus):
    def __init__(self, harness, wave):
        board_bench.log = board_bench.bench.log = lambda text: None
        super().__init__(harness, wave, '0', '0')


def record(harness, device, elf, folder, limit=120_000_000):
    """(events, clocks). An event is [device, read, register, index, value]."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    binary = folder / 'program.bin'
    subprocess.run([CROSS + 'objcopy', '-O', 'binary', str(elf), str(binary)], check=True)
    os.environ['DEVICE'] = device
    bus = Listener(str(harness), str(folder / 'lines.txt'))
    bus.call('l %s' % binary)
    last, seen = bus.clock, 0
    while bus.clock - last < QUIET and bus.clock < limit:
        bus.call('i 20000')
        bus.drain()
        if bus.history.end != seen:
            last, seen = bus.clock, bus.history.end
    clocks = bus.clock
    bus.sim.stdin.close()
    bus.sim.wait()
    events = [[b.device, b.read, b.register, b.index, b.value] for b in bus.history.events]
    (folder / 'trace.json').write_text(json.dumps(events))
    return events, clocks


if __name__ == '__main__':
    events, clocks = record(*sys.argv[1:5])
    print('%d bytes, %.1f ms' % (len(events), clocks / 60e3))
