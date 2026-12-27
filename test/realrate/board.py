"""The chip in a Verilator model, for runs at the real rate of a protocol.

The simulation of test/ (Icarus Verilog, cocotb) needs about 15 s for a
millisecond. This one is fast enough for a second of chip time. It is the
same Verilog, src/chameleon.v, with the memory model of demos/jtag-gdb, and it
is driven at the Tiny Tapeout pins only. Pin numbers as in test/blind_bench.py.

    b = Board()
    b.load(0, 'ir_nec/nec_tx.cham', tick_us=562.5 / 16, outs=[out(0)])
    b.start(0)
    b.put(0, [word])
    b.wait_us(120000)
    b.edges(out(0))
"""

import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from chameleon import asm, host  # noqa: E402

TOP = 'tt_um_vignesh_nagarajan_vn_chameleon'
BUILD = os.environ.get('REALRATE_BUILD') or os.path.join(
    os.path.expanduser('~'), '.cache', 'chameleon', 'realrate')
CLOCK_HZ = 60e6
US = CLOCK_HZ / 1e6             # clocks in a microsecond


def out(n):
    return n


def bidir(n):
    return 8 + n


def ui(n):
    return 16 + n


def in_code(pin):
    if pin is None:
        return None
    return host.in_pin_ui(pin - 16) if pin >= 16 else host.in_pin_uio(pin - 8)


def rng(name):
    return random.Random('%s/%s' % (name, os.environ.get('SEED', '1')))


def build():
    """Verilate the chip once. Returns the program."""
    exe = os.path.join(BUILD, 'V' + TOP)
    parts = [os.path.join(ROOT, 'src', 'chameleon.v'),
             os.path.join(ROOT, 'demos', 'jtag-gdb', 'rtl', 'sram_macro.v'),
             os.path.join(HERE, 'harness.cpp')]
    if os.path.exists(exe) and all(os.path.getmtime(p) < os.path.getmtime(exe) for p in parts):
        return exe
    os.makedirs(BUILD, exist_ok=True)
    subprocess.run(
        ['verilator', '--cc', '--exe', '--build', '-j', '2', '-O3', '--x-assign', 'fast',
         '--x-initial', 'fast', '-Wno-fatal', '-Wno-lint', '-Wno-style', '-Wno-TIMESCALEMOD',
         '-Wno-MULTIDRIVEN', '--top-module', TOP, '-Mdir', BUILD, '-CFLAGS', '-O3', *parts],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return exe


class Board:
    def __init__(self, od=()):
        fd, self.wave = tempfile.mkstemp(suffix='.wave')
        os.close(fd)
        self.sim = subprocess.Popen([build(), self.wave], text=True,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.clock = self.fights = self.begin = 0
        self.trace, self._tail = [], None
        self.programs, self.divs = {}, {}
        if od:
            self.ask('o %d' % sum(1 << p - 8 for p in od))
        self.ask('i 60')

    def close(self):
        self.sim.stdin.close()
        self.sim.wait()
        if self._tail:
            self._tail.close()
        os.unlink(self.wave)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def ask(self, line):
        self.sim.stdin.write(line + '\n')
        self.sim.stdin.flush()
        clock, fights, *rest = self.sim.stdout.readline().split()
        self.clock, self.fights = int(clock), int(fights)
        return rest[0] if rest else ''

    # Time and pins. Times are real microseconds of the chip.

    def us(self):
        return self.clock / US

    def wait_us(self, us):
        self.ask('i %d' % max(0, round(us * US)))

    def until(self, pin, level, timeout_us):
        return self.ask('u %d %d %d' % (pin, level, round(timeout_us * US))) == '1'

    def drive(self, pin, level):
        self.ask('d %d %d' % (pin, 2 if level is None else level))

    def wire(self, source, target):
        """An input follows a pin. With several sources, any 0 wins."""
        self.ask('w %d %d' % (source, target))

    def play(self, pin, pulses, at=None):
        """Drive [(level, us)] on a pin from `at` us (default now) on, in the
        background. The levels alternate; the last one stays."""
        pulses = list(pulses)
        assert all(a[0] != b[0] for a, b in zip(pulses, pulses[1:]))
        at = self.us() if at is None else at
        clock, edges = at, []
        for _, width in pulses[:-1]:
            clock += width
            edges.append(round(clock * US))
        first = round(at * US)
        waits = [b - a for a, b in zip([first] + edges, edges)]
        self.ask('e %d %d %d %s' % (pin, pulses[0][0], first, ' '.join(map(str, waits))))
        return at + sum(w for _, w in pulses)

    def changes(self):
        """[(clock, pins)] of every change so far."""
        self._tail = self._tail or open(self.wave)
        for line in self._tail:
            clock, pins = line.split()
            self.trace.append((int(clock), int(pins)))
        return self.trace

    def edges(self, pin, start=None):
        """[(us, level)] of every change of a pin, the level at the start first."""
        start = self.begin if start is None else start
        result = []
        for clock, pins in self.changes():
            t, level = clock / US, pins >> pin & 1
            if t <= start:
                result = [(start, level)]
            elif not result or level != result[-1][1]:
                result.append((t, level))
        return result

    def pulses(self, pin, start=None):
        """[(level, us)], the last one up to now."""
        e = self.edges(pin, start) + [(self.us(), None)]
        return [(level, b - a) for (a, level), (b, _) in zip(e, e[1:])]

    def samples(self, pins, rate, start=None, end=None):
        """One sample for each 1/rate s, bit k is pins[k]. For sigrok."""
        start = self.begin if start is None else start
        end = self.us() if end is None else end
        result, step, level = [], 1e6 / rate, 0
        for clock, word in self.changes() + [(end * US, None)]:
            t = clock / US
            if t > start:
                count = round((min(t, end) - start) / step) - len(result)
                result += [level] * count
            if word is not None:
                level = sum((word >> p & 1) << n for n, p in enumerate(pins))
        return result

    # The host.

    def write(self, addr, words):
        self.ask('s ' + bytes(host.write_frame(addr, words)).hex())

    def read(self, addr, count=1):
        answer = self.ask('s ' + bytes(host.read_frame(addr, count)).hex())
        return host.parse_read(bytes.fromhex(answer), count)

    def load(self, engine, path, tick_us, base=0, outs=(), ins=(), od=(), change=None, **cfg):
        """As Bench.load in test/blind_bench.py. `path` is under programs/, or
        an absolute path. `change` maps word numbers to new words, for a
        control with a wrong program."""
        prog = asm.assemble_file(os.path.join(ROOT, 'programs', path), base)[0]
        for k, word in (change or {}).items():
            assert prog.words[k] != word
            prog.words[k] = word
        self.write(prog.base, prog.words)
        for k, pin in enumerate(outs):
            if pin is None:
                continue
            src = host.src_engine(engine, k)
            if pin < 8:
                self.write(host.xbar_out_addr(pin), [host.route(src)])
            else:
                self.write(host.xbar_bidir_addr(pin - 8),
                           [host.route(src, src, open_drain=pin in od)])
        self.write(host.xbar_in_addr(engine), [host.input_selects([in_code(p) for p in ins])])
        div = round(tick_us * CLOCK_HZ / 1e6 / 4 * 256)
        assert 0x100 <= div < 1 << 24, 'tick out of range'
        self.write(host.engine_addr(engine, host.CFG0), host.cfg_words(prog.config(), div, **cfg))
        self.programs[engine], self.divs[engine] = prog, div
        return prog

    def start(self, *engines):
        for e in engines:
            self.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
        self.begin = self.us()

    def levels(self, engine):
        """(words in the TX FIFO, words in the RX FIFO)"""
        status = self.read(host.engine_addr(engine, host.FIFO_STATUS))[0]
        return status & 3, status >> 2 & 3

    def put(self, engine, words, poll_us=20):
        for word in words:
            while self.levels(engine)[0] == 2:
                self.wait_us(poll_us)
            self.write(host.engine_addr(engine, host.TX_FIFO), [word])

    def get(self, engine, count, timeout_us, poll_us=20):
        """Up to `count` RX words that arrive before the timeout."""
        words, end = [], self.us() + timeout_us
        while len(words) < count:
            for _ in range(min(self.levels(engine)[1], count - len(words))):
                words += self.read(host.engine_addr(engine, host.RX_FIFO))
            if len(words) < count:
                if self.us() > end:
                    break
                self.wait_us(poll_us)
        return words


class Answering(Board):
    """A board with a device on `pin` that answers. Once `device` is set, it is
    called every `grain` clocks with the levels of all pins, and returns True
    while it pulls the pin low. The host's SPI goes on beside it."""

    device = None

    def __init__(self, pin, grain, **more):
        super().__init__(**more)
        self.pin, self.grain, self.pins = pin, grain, 0

    def step(self, spi=4, count=1):     # spi: CS_N, SCK and MOSI
        for _ in range(count):
            low = self.device(self.pins)
            self.pins = int(super().ask('h %d %d %d %d' % (spi, self.pin, 0 if low else 2,
                                                           self.grain)))

    def ask(self, line):
        if not self.device or line[0] not in 'is':
            return super().ask(line)
        if line[0] == 'i':
            return self.step(count=-(-int(line[2:]) // self.grain))
        half, answer = -(-6 // self.grain), 0
        bits = '{:0{}b}'.format(int(line[2:], 16), 4 * len(line[2:]))
        self.step(0, half)
        for b in bits:
            self.step(int(b), half)
            answer = answer << 1 | self.pins >> 7 & 1
            self.step(2 | int(b), half)
        self.step(0, half)
        self.step(4, 2 * half)
        return '{:0{}x}'.format(answer, len(bits) // 4)
