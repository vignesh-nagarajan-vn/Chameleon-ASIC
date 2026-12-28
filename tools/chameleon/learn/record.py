"""The host that listens: it runs record.cham on the chip and reads the time stamps
back over SPI. Its takes are all that the learner gets.

    python3 -m chameleon.learn.record        # from tools/: how fast a line may be
"""
import os
import random
import subprocess

from .. import asm, host
from ..protogen import bench

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = 2
ROOM = 1000                         # words for stamps in the shared memory, a few less than there are
WORD, FRAME = 400, 1000             # clocks for a word over SPI, and for a frame around it
QUIET = 20000                       # clocks without an edge before the host starts over
WRAP = 1 << 32


def verilate(build):
    """The simulator of bench.cpp in this folder, from the frozen Verilog."""
    exe = os.path.join(build, 'V' + bench.TOP)
    sources = [os.path.join(bench.ROOT, 'src', 'chameleon.v'),
               os.path.join(bench.ROOT, 'demos', 'jtag-gdb', 'rtl', 'sram_macro.v'), os.path.join(HERE, 'bench.cpp')]
    if not os.path.exists(exe) or any(os.path.getmtime(f) > os.path.getmtime(exe) for f in sources):
        os.makedirs(build, exist_ok=True)
        run = subprocess.run(
            ['verilator', '--cc', '--exe', '--build', '-j', str(min(8, os.cpu_count())), '-O3', '--x-assign', 'fast',
             '--x-initial', 'fast', '-Wno-fatal', '-Wno-lint', '-Wno-style', '-Wno-TIMESCALEMOD', '-Wno-MULTIDRIVEN',
             '--top-module', bench.TOP, '-Mdir', build, '-CFLAGS', '-O2'] + sources, capture_output=True, text=True)
        if run.returncode:
            raise RuntimeError((run.stdout + run.stderr)[-3000:])
    return exe


class Wire:
    """The chip with a wire, seen from the host."""

    def __init__(self, exe):
        self.p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def tell(self, *words):
        self.p.stdin.write(' '.join(map(str, words)) + '\n')

    def ask(self, *words):
        self.tell(*words)
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError('the simulator ended')
        return [int(w) for w in line.split()]

    def read(self, address, count=1):
        return self.ask('R', address, count)

    def close(self):
        self.p.stdin.close()
        self.p.wait()


def record(wire, edges):
    """Plays the edges to the chip and returns the takes of hear.py. The edges go to the
    pin and nowhere else."""
    with open(os.path.join(HERE, 'record.cham')) as f:
        program = asm.assemble_one(f.read())
    level, stamps = program.labels['level'], program.labels['stamps']
    control, count = host.engine_addr(ENGINE, host.CONTROL), host.engine_addr(ENGINE, host.DEBUG0 + 1)
    wire.tell('S', *(n for e in edges for n in e))
    wire.tell('W', 0, *program.words)
    wire.tell('W', host.engine_addr(ENGINE, host.CFG0), *host.cfg_words(program.config(), 0x100))
    wire.tell('W', control, host.CTRL_START)
    wire.tell('G')
    clock = host.global_addr(host.G_CYCLES)
    takes, kept, begun, idle, shortest = [], [], None, None, None
    over = False

    def calm():
        """Clocks without an edge after which the host starts over. On a slow line that
        takes less than two chips, so any gap will do. On a fast line only the long pause."""
        if shortest is None:
            return 10 * QUIET
        return 12 * shortest if shortest > 2000 else max(QUIET, 200 * shortest)

    def end(full):
        nonlocal kept
        if kept or full:
            takes.append((begun, idle, kept, full))
        kept = []

    def start(after=None):
        """Starts the program again. after: the level that the line should have now."""
        nonlocal begun, idle, got
        wire.tell('W', control, host.CTRL_START)
        here, time = wire.read(level, 2)
        if here & 1 != after:                       # an edge came in between
            end(False)
            begun, idle = time, here & 1
        got = 0

    got = 0
    here, begun = wire.read(level, 2)
    idle = here & 1
    seen, since = 0, begun                          # the last count, and when it was new
    while not over:
        n, now = wire.read(count)[0], wire.read(clock)[0]
        if n != seen:
            seen, since = n, now
        if shortest is not None and (ROOM - n) * shortest < 4 * FRAME or n >= ROOM:
            wire.tell('W', control, host.CTRL_STOP)
            n = wire.read(count)[0]
            kept += wire.read(stamps + got, n - got)
            end(True)
            start()
            seen, since = 0, begun
            continue
        still = (now - since) % WRAP
        if n > got:                                 # words to read, while the memory fills on
            most = 8 if shortest is None else int(((ROOM - n) * shortest - 4 * FRAME) / WORD)
            if still > calm():
                most = n
            if most < 1:
                continue
            new = wire.read(stamps + got, min(n - got, most))
            for a, b in zip(kept[-1:] + new, new if kept else new[1:]):
                if b > a and (shortest is None or b - a < shortest):
                    shortest = b - a
            kept += new
            got += len(new)
            continue
        if got and still > calm():
            start(idle ^ len(kept) & 1)
            seen, since = 0, now
        elif not got and still > 4 * calm() and not wire.ask('N')[1]:
            over = True                             # the sender has said all it had to say
        wire.tell('T', min(100000, 10 * shortest) if shortest else 200)
    end(False)
    return takes


def limit(wire, chip, edges=5000, burst=600):
    """(edges lost, largest error of a time between two edges in clocks) for a line with
    chips of so many clocks: random runs, in bursts that fit the memory."""
    rng, time, line = random.Random('limit/%s' % chip), 1000.0, [(0, 0)]
    for n in range(edges):
        if n % burst == 0:
            time += 500000
        time += chip * rng.choice((1, 1, 1, 1, 2, 3, 5))
        line.append((round(time), (n + 1) % 2))
    stamps = [s for _, _, part, _ in record(wire, line) for s in part]
    lost = edges - len(stamps)
    sent = [c for c, _ in line[1:]]
    return lost, None if lost else max(abs((b - a) - (d - c)) for a, b, c, d in zip(sent, sent[1:], stamps, stamps[1:]))


if __name__ == '__main__':
    here = Wire(verilate(os.path.join(HERE, 'build', 'record')))
    print('clocks a chip | chips a second | edges lost of 5,000 | largest error, clocks')
    for size in 16, 15, 14, 13, 12.5, 12, 11.5, 11, 10, 8:
        print('%13s | %14s | %19s | %s' % (size, format(round(60e6 / size), ',d'), *limit(here, size)))
    here.close()
