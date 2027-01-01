"""Measures one predicted deadline of a program on the RTL, through the pins (rules.md section 6).

    python3 formal/ontime/rtl.py                 # the programs in the order of the rules, writes rtl_results.json
    python3 formal/ontime/rtl.py --only uart     # programs whose name holds this text, prints only
    python3 formal/ontime/rtl.py --short         # a few programs for CI, compared with rtl_results.json
    python3 formal/ontime/rtl.py --own           # small programs made for this file, prints only
    python3 formal/ontime/rtl.py --calibrate     # measures the constants below again, and compares

For each program: find a run along the way of the deadline (witness.py), turn it into SPI frames
and pad levels with a clock for each edge, play it three times into the chip top in Icarus
(test_rtl.py), and judge by the output pads and by what the host reads over SPI. The word of the
deadline comes one clock before it, at it, and one clock after it.

Three things are kept apart. The plan may use the golden model: it picks the deadline and the
settings at which something can be seen. The verdict uses only what came out of the pins. As an
extra check, the pins are compared with the golden model in every clock.

All clocks here count from the first issue of the engine.
"""

import argparse
import hashlib
import json
import math
import multiprocessing
import os
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from types import SimpleNamespace

import library
import measure
import timing
import witness
from library import HERE, ROOT
from chameleon import asm, host, isa, model as golden

WORK = os.environ.get('ONTIME_RTL') or os.path.join(tempfile.gettempdir(), 'ontime_rtl')
BIT, HALF = 12, 6               # clocks of one SCK period and of half of it: 5 MHz
LOOK = 120                      # clocks that a word lies in the RX FIFO before the host takes it
LIMIT = 100_000                 # clocks of a run behind the start
AFTER = 20_000                  # clocks behind the deadline that are compared, unless the first edge comes later
PATIENCE = 900                  # seconds for one program
MANY = 24                       # edges behind the deadline that are enough
DIVS = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 176, 256)

# Measured by --calibrate on programs of this file, at the pads.
START = 7                       # from the last SCK edge of the start command to the first issue, at the best phase
PHASE = 3                       # that phase, modulo 4, for engine 0
EDGE = {'push': 55, 'set': 55, 'clear': 55, 'pop': 32, 'drop': 32, 'level': 23, 'status': 23}   # the SCK edge that counts
DELAY = {'push': 2, 'set': 2, 'clear': 2, 'pop': 2, 'drop': 2, 'level': 3, 'status': 2}        # clocks from it to the effect
# A level is read in the first slot of the engine from then on. 'drop' is a read that ends behind its first bit: the word
# has left the FIFO, and the link is free again.
ADDRESS = {'push': lambda e: host.engine_addr(e, host.TX_FIFO), 'pop': lambda e: host.engine_addr(e, host.RX_FIFO), 'drop': lambda e: host.engine_addr(e, host.RX_FIFO),
           'level': lambda e: host.engine_addr(e, host.FIFO_STATUS), 'status': lambda e: host.global_addr(host.G_IRQ_STATUS),
           'set': lambda e: host.global_addr(host.G_FLAGS_SET), 'clear': lambda e: host.global_addr(host.G_FLAGS_CLR)}

SHORT = ('uart_tx/uart_tx.cham#uart_tx', 'spi_controller/spi_controller.cham#spi_controller', 'mdio/mdio_sta.cham#mdio_sta',
         'tlc5620/tlc5620_dac.cham#tlc5620_dac', 'cec/cec_rx.cham#cec_rx', 'ad5626/ad5626_dac.cham#ad5626_dac')
NAMED = ('uart_tx uart_rx lane_uart_tx lane_uart_rx usb_ls_tx usb_ls_rx usb_ls_packets usb_pd i2c_controller i2c_transfer '
         'i2c_target i2c_break uart_break usb_break_up usb_break_down usb_break_reset jtag eth10_tx eth10_rx ping_answer '
         'ping_send mdio_sta spi_controller').split()


class No(Exception):
    """Why a deadline cannot be measured here."""


# ------------------------------------------------------------------ the simulator

def build():
    """The chip top, the SRAM model and the test bench of test/, unchanged. No waves."""
    os.makedirs(WORK, exist_ok=True)
    test, src = os.path.join(ROOT, 'test'), os.path.join(ROOT, 'src')
    files = [os.path.join(test, 'sram_model', f) for f in sorted(os.listdir(os.path.join(test, 'sram_model'))) if f.endswith('.v')]
    files += [os.path.join(src, f) for f in ('chameleon.v', 'sram_bb.v')] + [os.path.join(test, 'tb.v')]
    subprocess.run(['iverilog', '-g2012', '-o', os.path.join(WORK, 'sim.vvp'), '-s', 'tb', '-DFUNCTIONAL', '-DSIM', '-I' + src]
                   + files, check=True)


def config_of(*what):
    return subprocess.run([sys.executable, '-m', 'cocotb_tools.config', *what], check=True, capture_output=True, text=True).stdout.strip()


def simulate(runs):
    """Plays runs in the format of test_rtl.py."""
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        job, out = os.path.join(d, 'job.json'), os.path.join(d, 'out.json')
        with open(job, 'w', encoding='utf-8') as f:
            json.dump(runs, f)
        env = dict(os.environ, COCOTB_TEST_MODULES='test_rtl', COCOTB_TOPLEVEL='tb', TOPLEVEL_LANG='verilog', ONTIME_JOB=job,
                   ONTIME_OUT=out, COCOTB_RESULTS_FILE=os.path.join(d, 'results.xml'), PYGPI_PYTHON_BIN=config_of('--python-bin'),
                   PYTHONPATH=os.pathsep.join([HERE, os.environ.get('PYTHONPATH', '')]),
                   GPI_USERS=config_of('--libpython') + ';' + config_of('--pygpi-entry-point'))
        r = subprocess.run(['vvp', '-m', config_of('--lib-entry', 'vpi', 'icarus'), os.path.join(WORK, 'sim.vvp'), '-none'],
                           cwd=d, env=env, capture_output=True, text=True)
        if not os.path.exists(out):
            raise RuntimeError('the simulation failed:\n' + (r.stdout + r.stderr)[-3000:])
        with open(out, encoding='utf-8') as f:
            return json.load(f)


def together(runs, pool, size=6):
    """The same on several processes."""
    return [r for part in pool.map(simulate, [runs[i:i + size] for i in range(0, len(runs), size)]) for r in part]


# ------------------------------------------------------------------ the chip as this file sets it up

class Chip:
    """One program on its engine, with its pads and inputs."""

    def __init__(self, setup, words, memory=()):
        self.e, self.base, self.words = setup['engine'], setup['base'], list(words)
        self.memory = dict(memory)          # words outside the program
        self.cfg, self.lanes = library.config(setup), setup.get('lanes') or {}
        self.filters = list(setup['filters'])
        self.route(setup)

    def route(self, setup):
        """Crossbar words. The pads of the program as the settings have them, every other pad without a source,
        and a pad of its own for each engine input: its own one if no other input shares it."""
        old = setup.get('xbar', {})
        zero, one = host.SRC_CONST0, host.SRC_CONST1
        self.out, self.bidir = [zero] * 6, [host.route(zero, zero)] * 8
        source = lambda k, no: no if k is None else host.src_engine(self.e, k)
        for p in setup['pads']:
            n = int(p['pad'][-1])
            if p['pad'].startswith('uio'):
                word = host.route(source(p['src'], zero), source(p['oe'], one), p['od'])
                self.bidir[n] = word | old.get('XB%d' % n, 0) & 1 << 17
            else:
                self.out[n] = source(p['src'], zero) | old.get('XO%d' % n, 0) & 1 << 17
        number = lambda pad: 5 + int(pad[-1]) if pad.startswith('uio') else int(pad[-1])
        self.pins = []
        for pad in setup['inputs']:
            n = number(pad) if pad else None
            self.pins.append(None if n in self.pins else n)
        free = [n for n in range(13) if n not in self.pins]
        self.moved = sum(n is None for n in self.pins)
        self.pins = [free.pop(0) if n is None else n for n in self.pins]

    def setup(self, div, memory):
        """Write frames: the words of `memory`, and all registers."""
        res = []
        for a in sorted(memory):
            if res and a == res[-1][0] + len(res[-1][1]):
                res[-1][1].append(memory[a])
            else:
                res.append([a, [memory[a]]])
        c = dict(self.cfg, div=div)
        conf = {k: c.pop(k) for k in ('entry', 'wrap_bottom', 'wrap_top', 'side_count')}
        res.append([host.engine_addr(self.e, host.CFG0), host.cfg_words(conf, **c)])
        res.append([host.xbar_out_addr(0), self.out])
        res.append([host.xbar_bidir_addr(0), self.bidir])
        res.append([host.xbar_in_addr(self.e), [host.input_selects(self.pins)]])
        res.append([host.X_FILTER_UI, list(host.filter_words(dict(zip(self.pins, self.filters))))])
        for l, regs in self.lanes.items():
            if regs:
                res.append([host.LANE + 0x80 * int(l), regs[:7]])
                res.append([host.LANE + 0x80 * int(l) + 8, regs[8:]])
        return res

    def levels(self, out, oe):
        """(uo_out[5:0], uio_out, uio_oe) for engine pins and enables, as architecture.md section 5.1 says."""
        def source(code, bits):
            return 1 if code == host.SRC_CONST1 else bits >> code - 8 * self.e & 1 if code >> 3 == self.e else 0
        uo = sum((source(w & 63, out) ^ w >> 17 & 1) << n for n, w in enumerate(self.out))
        val = drive = 0
        for n, w in enumerate(self.bidir):
            v, on = source(w & 63, out) ^ w >> 17 & 1, source(w >> 8 & 63, oe)
            if w >> 16 & 1:
                v, on = 0, on & (v ^ 1)
            val, drive = val | v << n, drive | on << n
        return uo, val, drive

    def inputs(self, events):
        """Engine inputs [(clock, 8 bits)] as levels of the input pads. A filter of N clocks gets its change N clocks early."""
        last, moves = 0, []
        for c, v in events:
            for k in range(8):
                if (v ^ last) >> k & 1:
                    moves.append((c - self.filters[k], k, v >> k & 1))
            last = v
        before = {}
        for c, k, _ in sorted(moves):
            if self.filters[k] and k in before and c - before[k] < self.filters[k]:
                raise No('an input pulse of the run is shorter than the filter')
            before[k] = c
        pads, res = 0, {None: (0, 0)}
        for c, k, v in sorted(moves):
            pads = pads | 1 << self.pins[k] if v else pads & ~(1 << self.pins[k])
            res[max(c, -16)] = pads & 31, pads >> 5
        first = res.pop(None)
        if -16 in res:
            first = res.pop(-16)
        return [[0, *first]] + [[c, *v] for c, v in sorted(res.items())]


# ------------------------------------------------------------------ frames

def frames(ops, e):
    """SPI frames for operations (clock of the effect, kind, argument, joined). A joined one continues the frame before it."""
    res = []
    for c, kind, arg, joined in ops:
        at = c - DELAY[kind]
        if joined:
            f = res[-1]
            k = EDGE[kind] + 32 * f['count']
            f['hold'][k] = at - f['last'] - 32 * BIT
            f['bytes'] += host._word_bytes(arg) if kind == 'push' else [0] * 4
            f['count'] += 1
        else:
            addr = ADDRESS[kind](e)
            data = host.write_frame(addr, [arg]) if kind in ('push', 'set', 'clear') else host.read_frame(addr, 1)
            f = {'bytes': data, 'first': at - BIT * EDGE[kind], 'hold': {}, 'count': 1}
            if kind == 'drop':
                f['bits'] = EDGE[kind] + 1
            res.append(f)
        f['last'] = at
    return res


def place(ops):
    """The clock of each operation (kind, argument, earliest, latest), in the order of the list, as early as the one link
    allows at 5 MHz. None for an operation before the start."""
    free, res, before = -START + 2 * BIT, [], None
    for kind, arg, lo, hi, *_ in ops:
        if lo is None:
            res.append((None, kind, arg, False))
            continue
        at = max(lo, free + HALF + EDGE[kind] * BIT + DELAY[kind])
        joined = at > hi and before == kind and kind in ('push', 'pop')
        if joined:
            at = max(lo, res[-1][0] + 32 * BIT)
        if at > hi:
            return None
        res.append((at, kind, arg, joined))
        before = kind
        bits = 0 if kind in ('push', 'set', 'clear', 'drop') else 63 - EDGE[kind]
        free = at - DELAY[kind] + bits * BIT + 2 * BIT
    return res


# ------------------------------------------------------------------ one experiment on both sides

class Memory(list):
    """Program memory that remembers what was read and written."""

    def __init__(self, words):
        super().__init__(words)
        self.read, self.written = set(), set()

    def __getitem__(self, a):
        self.read.add(a)
        return super().__getitem__(a)

    def __setitem__(self, a, v):
        self.written.add(a)
        super().__setitem__(a, v)


def on_model(chip, x):
    """The golden model with its real lanes. Same result as on_rtl, and the issues and retires of the engine."""
    m, e = golden.Model(), chip.e
    for a, w in {**dict(enumerate(chip.words, chip.base)), **chip.memory}.items():
        m.mem[a] = w
    m.mem = Memory(m.mem)
    m.engines[e].cfg.update(**dict(chip.cfg, div=x.div))
    for l, regs in chip.lanes.items():
        for a, w in enumerate(regs or []):
            if a != 7:
                m.lanes[int(l)].write_cfg(a, w)
    m.start_before(e)
    zero = 4 + e
    when = lambda c, k: -zero if c is None else -(-c // 4) * 4 if k == 'level' else c
    ops = sorted([(when(c, k), k, a) for c, k, a, _ in x.ops], key=lambda o: o[0])
    ins = [(max(c, -zero), v) for c, v in x.inputs]
    pads, trace, reads, flags, outside = [], [], [], [0, 0], 0
    for c in range(-zero, x.end):
        while ins and ins[0][0] <= c:
            outside = ins.pop(0)[1]
        while ops and ops[0][0] <= c:
            _, kind, arg = ops.pop(0)
            if kind == 'push':
                m.host_push(e, arg)
            elif kind == 'pop':
                reads.append(m.host_pop(e) or 0)
            elif kind == 'drop':
                m.host_pop(e)
            elif kind == 'level':
                t, r = len(m.engines[e].tx), len(m.engines[e].rx)
                reads.append(t | r << 2 | (t == 2) << 4 | (r == 0) << 5)
            elif kind == 'status':
                reads.append(sum(q.irq << i | q.rx_overflow << 8 + i for i, q in enumerate(m.engines)))
            else:
                flags[kind == 'clear'] |= arg
                m.host_flag_write(*flags)
        flags = [0, 0]
        row = list(chip.levels(*m.pad_out(e)))
        if not pads or pads[-1][1:] != row:
            pads.append([c] + row)
        m.pad_in[e] = outside
        for k in x.loop:
            n = chip.pins[k] - 5
            if row[2] >> n & 1:
                m.pad_in[e] = m.pad_in[e] & ~(1 << k) | (row[1] >> n & 1) << k
        m.step()
        t = m.trace
        if t['engine'] == e and (t['issue'] or t['retire']):
            trace.append((c, t['pc'], t['issue'], t['retire']))
    return SimpleNamespace(pads=pads, reads=reads, trace=trace, loaded=m.mem.read, written=m.mem.written)


def for_rtl(chip, x, memory, slip=0):
    """A run for test_rtl.py. With `slip` every frame comes that many clocks too late."""
    setup = chip.setup(x.div, memory)
    for c, kind, arg, _ in x.ops:
        if c is None:
            setup.append([ADDRESS[kind](chip.e), [arg]])
    move = lambda c: c + START
    return {'setup': setup, 'start': [host.engine_addr(chip.e, host.CONTROL), host.CTRL_START], 'phase': (PHASE + chip.e) % 4,
            'inputs': [[move(c) if n else 0, u, b] for n, (c, u, b) in enumerate(chip.inputs(x.inputs))],
            'frames': [{'bytes': f['bytes'], 'first': move(f['first']) + slip, 'hold': f['hold'], 'bits': f.get('bits', 8 * len(f['bytes']))}
                       for f in frames([o for o in x.ops if o[0] is not None], chip.e)],
            'loop': sum(1 << chip.pins[k] - 5 for k in x.loop), 'end': move(x.end)}


def from_rtl(x, r):
    """The pads and the words that the host read, in the clocks of this file."""
    kinds = [k for c, k, _, joined in x.ops if c is not None and not joined]
    words = []
    for k, f in zip(kinds, r['frames']):
        if k in ('pop', 'level', 'status'):
            words += host.parse_read(f, len(f) // 4 - 1)
    return SimpleNamespace(pads=[[c - START] + v for c, *v in r['pads']], reads=words)


def on_rtl(chip, xs, model, slip=0):
    """Three or more experiments in one simulation. The memory is loaded once, and again where the program stores."""
    whole = {**dict(enumerate(chip.words, chip.base)), **chip.memory}
    for m in model:
        whole.update({a: 0 for a in m.loaded if a not in whole})
    dirty = set().union(*(m.written for m in model)) & set(whole)
    runs = [for_rtl(chip, x, whole if not n else {a: whole[a] for a in dirty}, slip) for n, x in enumerate(xs)]
    return [from_rtl(x, r) for x, r in zip(xs, simulate(runs))]


# ------------------------------------------------------------------ the plan of one deadline

class Run(measure.Run):
    def host(self, critical=None, at=None, fill=0):
        """As in measure.Run, also if no take before the deadline finds a word."""
        sc = self.sc
        if all(w is None for w in sc['words']):
            self.sc = dict(sc, took=[], words=[], fifo=[f for f in sc['fifo'] if f[1] != 'txe'])
        super().host(critical, at, fill)
        self.sc = sc


class Case(measure.Case):
    """A measure.Case at a DIV of our choice."""

    def __init__(self, cert, tm, sc, d, marks, div):
        super().__init__(cert, tm, sc, d, marks)
        self.div = div
        self.ok, self.short = self.phase()

    def run(self, offset, fill=measure.FILLS[0], hold=None, upto=False):
        """As in measure.Case, but not longer than a run on the RTL can be."""
        r = Run(self.cert, self.sc, hold or self.hold, self.div)
        r.pushes, r.pops = [], []
        r.environment()
        r.sl, r.sp = r.when(self.l), r.issued(self.p)
        r.host(self.critical, r.sl + offset, fill)
        waits = self.tm.waits
        end = min(measure.clock(self.l + 400 + measure.WINDOW, self.div), max(r.sl + AFTER, LIMIT) + 64)
        return r.go(r.sl + 1 if upto else end, lambda c, pc: c > r.sl and pc in waits)


def windows(case, r):
    """What the host has to do before the deadline: (kind, argument, earliest, latest), in clocks. `r` is a measure.Run."""
    sc, hold = case.sc, case.hold
    at = lambda t: r.issued(t) - measure.START
    ops = []
    real = [(t, w) for t, w in zip(sc['took'], sc['words']) if w is not None]
    none = [t for t, w in zip(sc['took'], sc['words']) if w is None]
    none += [t for t, k, v in sc['fifo'] if k == 'txe' and v]
    some = [t for t, k, v in sc['fifo'] if k == 'txe' and not v]
    for n, (t, w) in enumerate(real):
        low = [at(u) for u in none if u <= t and (not n or u >= real[n - 1][0])]
        if n > 1:
            low.append(at(real[n - 2][0]) + 1)
        if hold and t == hold[0]:
            low.append(at(t) - 1)
        high = [at(t) - 1] + [at(u) - 1 for u in some if u <= t and (not n or u > real[n - 1][0])]
        ops.append(['push', w, max(low) if low else None, min(high)])
    for n in range(len(sc['gave'])):
        low, high = [at(sc['gave'][n]) + 1], []
        if n + 2 < len(sc['gave']):
            high.append(at(sc['gave'][n + 2]) - 1)
        for u, k, full in sc['fifo']:
            before = sum(g < u for g in sc['gave'])
            if k == 'rxf' and full and before - 2 <= n < before:
                low.append(at(u))
            if k == 'rxf' and not full and n == before - 2:
                high.append(at(u) - 1)
        if high:
            ops.append(['pop', 0, max(low), min(high), n])
    # Flags: a write of the host wherever the program wants to see another level than there is.
    level, since, kept = {}, {}, {}
    for t, k, v in sorted(sc['flags'], key=lambda f: f[0]):
        if k == 'evt':
            for q in range(8):
                if abs(v) >> q & 1:
                    level[q], since[q] = int(v > 0), at(t) + 1
            continue
        held = hold and any(s[0] == t == hold[0] and s[2] == 'flag' and s[3] == k for s in sc['stops'])
        if held and level.get(k, 0) == v:
            ops.append(['clear' if v else 'set', 1 << k, since.get(k), r.when(t) - measure.START - 1])
            level[k] = 1 - v
        if level.get(k, 0) != v:
            ops.append(['set' if v else 'clear', 1 << k, at(t) - 1 if held else since.get(k), at(t) - 1])
            level[k] = v
        since[k] = at(t)
    return sorted(ops, key=lambda o: o[3])


def engine_inputs(case, r):
    """[(clock, 8 bits)] on the inputs of the engine."""
    res, last = [], 0
    for c, _, _, f in sorted(r.events, key=lambda ev: ev[:3]):
        f()
        if r.m.pad_in[0] != last:
            last = r.m.pad_in[0]
            res.append((c - measure.START, last))
    return res


class Plan:
    """The three runs of one deadline at one DIV, or No with the reason. `lane` allows runs that use a lane."""

    def __init__(self, chip, cert, tm, sc, d, marks, div, lane=False):
        self.lane, self.retimed = lane, False
        self.chip, self.cert, self.tm, self.sc, self.d, self.div = chip, cert, tm, sc, d, div
        case = self.case = Case(cert, tm, sc, d, marks, div)
        if not case.ok:
            raise No('the model is not where the scenario says')
        r = measure.Run(cert, sc, case.hold, div)
        r.pushes, r.pops = [], []
        r.environment()
        self.sl, self.sp = r.when(case.l) - measure.START, r.issued(case.p) - measure.START
        if self.sl > LIMIT:
            raise No('the run is too long')
        self.reads = {'moves': [], 'loses': ['status', 'pop', 'pop']}.get(d['late'], ['level'])
        self.before = windows(case, r)
        for n, t in enumerate(sc['gave']):
            # The interface looks at the head of the FIFO some clocks before the pop (host-interface.md section 3.2).
            for o in self.before:
                if o[0] == 'pop' and o[4] == n:
                    o[2] += LOOK
        if case.critical[0] == 'read' and self.sl - 2 - (r.issued(sc['gave'][case.critical[1]]) - measure.START) < LOOK:
            raise No('too fast for the link')
        self.critical = case.critical[0]
        if self.schedule(0) is None:
            raise No('too fast for the link')
        self.inputs = engine_inputs(case, r)
        chip.inputs(self.inputs)
        self.choose()

    def schedule(self, offset, fill=0):
        kind = 'push' if self.critical == 'word' else 'drop' if self.d['late'] == 'waits' else 'pop'
        at = self.sl + offset
        now = [[kind, fill if kind == 'push' else 0, at, at]]
        return place(self.before + now + [[k, 0, -1 << 30, 1 << 40] for k in self.reads])

    def choose(self):
        """A host word with which one clock too late can be seen, and the end of the runs. First with pads that read back
        what the chip drives on them, as on a real wire. The runs of the scenario know nothing of that, so if the program
        then goes another way, the test bench drives the inputs as the scenario says."""
        wires = [k for k, n in enumerate(self.chip.pins) if n > 4 and not self.chip.filters[k]]
        why = None
        for self.loop in (wires, []):
            try:
                return self.find_word()
            except No as e:
                why = why or str(e)
        raise No(why)

    def find_word(self):
        why = 'not visible at the pins'
        for fill in measure.FILLS:
            self.fill, self.upto = fill, LIMIT
            a, b = self.case.run(-1, fill), self.case.run(0, fill)
            seen = self.case.compare(a, b)
            still = self.d['late'] == 'moves' and seen == {'kind': 'one tick later', 'edges': 0}
            strange = not still and not measure.expected(self.d['late'], seen)      # then the RTL has to show what is right
            if not self.lane and (self.sc['lanes'] or any(self.asks_lane(pc) for c, pc, *_ in a.trace if c <= a.sl)):
                raise No('needs a lane')
            self.upto = min(a.end - measure.START, LIMIT)
            if self.d['late'] == 'moves':
                at = [c for c, _, _ in self.edges(on_model(self.chip, self.experiment(-1)).pads, self.sl + 2)]
                far = [c for c in at if c > self.sl + 2] or at
                if not far:
                    why = 'no edge comes with any of the host words'
                    continue
                self.upto = min([self.upto, max(self.sl + AFTER, far[0] + 8)] + far[MANY:MANY + 1])
            else:
                self.upto = min(self.upto, self.sl + AFTER)
            self.play()
            if not self.same_way() and not (self.lane and self.follow(a)):
                raise No('needs an answer that the lane does not give' if self.lane else 'the model goes another way')
            self.expect = self.judge(self.model)
            if self.expect['right'] or strange:
                return
            why = 'not visible at the pins'
        raise No(why)

    def play(self):
        self.runs = [self.experiment(o) for o in (-2, -1, 0)]
        self.model = [on_model(self.chip, x) for x in self.runs]

    def asks_lane(self, pc):
        """Whether an instruction needs room, bits or a status of a lane. Setting a lane up needs nothing."""
        d = self.tm.ins[pc]
        n = d['name']
        return (n == 'out' and isa.OUT_DSTS[d['dst']] == 'lane' or n == 'in' and isa.IN_SRCS[d['src']] in ('lane', 'crc')
                or n in ('jmp', 'call', 'ret') and isa.CONDS[d['cond']].strip('!') == 'lane'
                or n == 'wait' and isa.WAIT_SRCS[d['src']] == 'lane' or n == 'mov' and isa.MOV_SRCS[d['src']] == 'lane'
                or n == 'lane' and isa.LANE_SUBS[d['sub']] == 'crc emit')

    def follow(self, a):
        """With a real lane the engine can take longer on the same way. Then the deadline is where it asks now.
        `a` is the run with the lane that is always ready."""
        way = [pc for c, pc, i, _ in a.trace if i and c <= a.sl]
        nth = sum(f and pc == self.d['from'] and c <= a.sp for c, pc, _, f in a.trace)
        x = self.experiment(-1)
        x.ops = [o for o in x.ops if o[0] is None or o[0] < self.sl - 1]
        x.end = min(4 * self.sl + 4000, LIMIT)
        m = on_model(self.chip, x)
        issues = [(c, pc) for c, pc, i, _ in m.trace if i][:len(way)]
        takes = [c for c, pc, _, f in m.trace if f and pc == self.d['from']]
        if [pc for _, pc in issues] != way or len(takes) < nth:
            return False
        self.upto += issues[-1][0] - self.sl
        self.sl, self.sp, self.retimed = issues[-1][0], takes[nth - 1], True
        if self.upto > LIMIT or self.schedule(0) is None:
            raise No('too fast for the link')
        self.play()
        return self.same_way()

    def experiment(self, offset):
        ops = self.schedule(offset, self.fill)
        tick = 4 * math.ceil(self.div / 256)
        last = [c + 46 * BIT for c, k, _, _ in ops if c is not None]
        return SimpleNamespace(ops=ops, inputs=self.inputs, loop=self.loop, div=self.div, end=max([self.upto + 2 * tick + 8] + last))

    def same_way(self):
        """The engine with real lanes and this host is at the deadline when the scenario says so, and has taken P."""
        for m in self.model[:2]:
            issue = {c: pc for c, pc, i, _ in m.trace if i}
            done = {c: pc for c, pc, _, f in m.trace if f}
            if issue.get(self.sl) != self.d['to'] or done.get(self.sp) != self.d['from']:
                return False
        return True

    # the verdict, from pads and reads alone

    def edges(self, pads, since=None, until=None):
        """[(clock, pad, level)] of the output pads. A released pad has the level z."""
        last, res = {}, []
        for c, uo, out, oe in pads:
            now = {'uo%d' % n: uo >> n & 1 for n in range(6)}
            now.update({'uio%d' % n: out >> n & 1 if oe >> n & 1 else 'z' for n in range(8)})
            for p, v in now.items():
                if last and last[p] != v and (since is None or c >= since) and (until is None or c < until):
                    res.append((c, p, v))
            last = now
        return res

    def tick_later(self, c):
        """The clock of an edge if its tick is the next one."""
        slots = (c - 2) // 4
        t = -(-slots * 256 // max(self.div, 256))
        if (c - 2) % 4 or measure.slot(t, self.div) != slots:
            return None
        return 2 + 4 * measure.slot(t + 1, self.div)

    def side_pads(self):
        """Pads that the instruction at the deadline moves with side-set, which a wait does not hold up."""
        d, cfg = self.tm.ins[self.d['to']], self.tm.cfg
        side = {cfg['side_base'] + i & 7 for i in range(cfg['side_count'])} if d['ss_en'] else ()
        return {p['pad'] for p in self.cert['pads'] if p['src'] in side or p['oe'] in side}

    def judge(self, runs):
        """Three results, of the RTL or of the model: what was seen, and whether it is the prediction."""
        early, good, late = runs
        cut, sl, side = self.upto + 2, self.sl, self.side_pads()
        same = self.edges(early.pads, until=cut) == self.edges(good.pads, until=cut) and early.reads == good.reads
        a = self.edges(good.pads, until=cut)
        fixed = lambda e: e[0] < sl + 2 or e[0] == sl + 2 and e[1] in side
        stay, move = [e for e in a if fixed(e)], [e for e in a if not fixed(e)]
        want = sorted(stay + [(self.tick_later(c), p, v) for c, p, v in move], key=str)
        end = self.tick_later(cut) or cut + 4 * (self.div // 256)
        cutoff = lambda es: [e for e in es if e[0] < end]
        got = sorted(self.edges(late.pads, until=end), key=str)
        shifted = None not in [e[0] for e in want] and cutoff(want) == got
        kind, by = 'nothing', None
        n = len(self.reads)
        g, l = good.reads[-n:] if n else [], late.reads[-n:] if n else []
        over = lambda r: r[0] >> 8 + self.chip.e & 1
        pads = self.edges(late.pads, until=cut) != a
        if self.d['late'] == 'moves':
            kind, by = ('one tick later', 'pads') if shifted and move else ('other', 'pads') if pads else (kind, by)
        elif self.d['late'] == 'loses':
            if over(l) and not over(g):
                kind, by = 'loses', 'RX_OVERFLOW'
        elif g[0] != l[0] or pads:
            left = (l[0] & 3) - (g[0] & 3) == 1 if self.critical == 'word' else (l[0] >> 2 & 3) - (g[0] >> 2 & 3) == -1
            by = ('pads and ' if pads and left else 'pads' if pads else '') + ('FIFO level' if left else '')
            kind = {'waits': 'one tick later' if left and (not pads or shifted) else 'other'}.get(self.d['late'], self.d['late'])
        res = {'on_time': same, 'kind': kind, 'seen_by': by, 'edges': len(cutoff(want)) - len(stay) if shifted else 0}
        res['right'] = same and measure.expected(self.d['late'], dict(res, edges=res['edges'] if self.d['late'] == 'moves' else 0))
        return res

    def against(self):
        """Inputs of the run at which a pad that the chip drives itself is read with the other level. The simulation
        drives every input pad from outside, so such a run is right for the chip but not for a real wire."""
        at = {}
        good = self.model[1]
        for t, pins in self.sc['pins']:
            c = (measure.clock(t + (self.case.hold[1] if self.case.hold and t >= self.case.hold[0] else 0), self.div)
                 - measure.START - 3)
            row = [p for p in good.pads if p[0] <= c][-1:]
            for k, v in pins:
                n = self.chip.pins[k] - 5
                if k not in self.loop and row and n >= 0 and row[0][3] >> n & 1 and row[0][2] >> n & 1 != v:
                    at[c, k] = v
        return len(at)

    def row(self):
        d, lines = self.d, self.tm.lines
        ops = [[c, k, a] for c, k, a, _ in self.runs[1].ops]
        return {'table': d['table'], 'from': d['from'], 'to': d['to'], 'from_line': lines[d['from']], 'to_line': lines[d['to']],
                'predicted': {'clocks': d['clocks'], 'ticks': d['ticks'], 'late': d['late']}, 'ticks': self.case.n,
                'shortest': self.case.n == d['ticks'] and self.case.short, 'div': self.div, 'own_div': self.tm.div,
                'least': 4 * (self.case.n * max(self.div, 256) // 256) - 1, 'last_good': self.sl - 1 - self.sp,
                'asked_at': self.sl, 'word': self.fill if self.critical == 'word' else None, 'host': ops,
                'against_own_pads': self.against(), 'inputs_moved': self.chip.moved, 'reads_own_pads': bool(self.loop),
                'lane': self.lane, 'longer_through_lane': self.retimed}

    def measure(self, slip=0):
        t = time.monotonic()
        got = on_rtl(self.chip, self.runs, self.model, slip)
        seen = self.judge(got)
        clip = lambda r: [r.pads[0][1:]] + [p for p in r.pads[1:] if p[0] < self.runs[0].end]
        equal = [clip(a) == clip(b) and a.reads == b.reads for a, b in zip(got, self.model)]
        res = dict(self.row(), seen=seen, reads=[r.reads for r in got], like_the_model=all(equal))
        right = seen['right'] and (res['last_good'] == res['least'] or self.retimed and res['last_good'] > res['least'])
        res['result'] = 'wrong' if not right else 'right' if res['shortest'] and not self.retimed else 'later'
        return dict(res, seconds=round(time.monotonic() - t, 1))


def divs(own, ticks):
    """DIVs to try: the program's own, then larger ones with the same fraction. If the run is too long with its own one,
    the smallest first."""
    fits = measure.clock(ticks, own) <= LIMIT
    return [own] * fits + [256 * n + (own & 255) for n in DIVS if not fits or 256 * n > own]


class FromStart(witness.Finder):
    """Only runs from the start of the program: a listed state in the middle cannot be set up through the pins."""

    def find(self, *a, listed=False, **k):
        return None if listed else super().find(*a, seconds=20, **k)


def plan(key, setup, cert, ex, g, tm, words):
    """The first deadline in the order of the rules that can be measured: (Plan or None, reasons). If each run needs a
    lane, the first that works with the real lane in place of the one that is always ready."""
    f = FromStart(ex, g)
    f.polls = cert['polls']
    why, lanes = [], []
    todo = tm.deadlines()
    for d in [d for d in todo if d['late'] == 'moves'] + [d for d in todo if d['late'] != 'moves']:
        name = '%s %d to %d' % (d['table'], tm.lines[d['from']], tm.lines[d['to']])
        r = f.deadline(d['table'], d['from'], d['to'])
        if r is None:
            why.append([name, 'no run from the start of the program found'])
            continue
        sc = witness.scenario(r[0], r[3])
        p = at_some_div(setup, words, cert, tm, sc, d, r[2])
        if isinstance(p, Plan):
            return p, why
        if p == 'needs a lane':
            lanes.append((sc, d, r[2]))
        why.append([name, p])
    for sc, d, marks in lanes:
        p = at_some_div(setup, words, cert, tm, sc, d, marks, True)
        if isinstance(p, Plan):
            return p, why
        why.append(['with the real lane: %s %d to %d' % (d['table'], tm.lines[d['from']], tm.lines[d['to']]), p])
    return None, why or [['', 'no deadline']]


def at_some_div(setup, words, cert, tm, sc, d, marks, lane=False):
    """A Plan at the first DIV that works, or the reason why none does."""
    # To see a wait in the FIFO level, a tick has to last until the host can read it.
    slow = 2 * BIT + HALF + EDGE['level'] * BIT + DELAY['level'] + 4
    reason = None
    for div in divs(tm.div, sc['ticks']):
        if d['late'] == 'waits' and 4 * (div // 256) < slow:
            reason = reason or 'not visible at the pins'
            continue
        if measure.clock(sc['ticks'], div) > LIMIT:
            reason = 'the run is too long' + (' with a DIV at which the wait can be seen' if d['late'] == 'waits' else '')
            continue
        try:
            return Plan(Chip(setup, words, sc['memory']), cert, tm, sc, d, marks, div, lane)
        except No as e:
            reason = str(e)
            if reason not in ('too fast for the link', 'not visible at the pins'):
                break
    return reason


def one(job):
    key, setup, shared = job
    _, words, lines = library.image(key, setup)
    return measured(key, setup, words, lines, lambda: library.explore(key, setup, shared))


def too_slow(*_):
    raise TimeoutError()


def measured(key, setup, words, lines, explore, slip=0):
    t = time.monotonic()
    signal.signal(signal.SIGALRM, too_slow)
    signal.alarm(PATIENCE)
    try:
        cert, ex, g = explore()
        p, why = plan(key, setup, cert, ex, g, timing.Timing(cert, lines, setup['input_from']), words)
        res = {'result': 'not measured'} if p is None else p.measure(slip)
        if why:
            res['passed_over'] = why
    except TimeoutError:
        res = {'result': 'not measured', 'passed_over': [['', 'no run found in %d minutes' % (PATIENCE // 60)]]}
    except No as e:
        res = {'result': 'not measured', 'passed_over': [['', str(e)]]}
    except library.explorer.Open as e:
        res = {'result': 'not measured', 'passed_over': [['', 'open: %s' % e]]}
    except Exception:
        res = {'result': 'not measured', 'passed_over': [['', 'error']], 'error': traceback.format_exc(limit=-4)}
    signal.alarm(0)
    res['all_seconds'] = round(time.monotonic() - t, 1)
    return key, res


# ------------------------------------------------------------------ programs

def order(keys):
    """The order of the rules: the named ones, then by the SHA-256 of the key."""
    name = lambda k: k.split('#')[1]
    named = sorted((k for k in keys if name(k) in NAMED), key=lambda k: NAMED.index(name(k)))
    return named, sorted((k for k in keys if name(k) not in NAMED), key=lambda k: hashlib.sha256(k.encode()).hexdigest())


def show(key, r):
    if r['result'] == 'not measured':
        return '%s: not measured. %s' % (key, '; '.join(': '.join(w) for w in r['passed_over'])) + r.get('error', '')
    s = r['seen']
    return '%s: %s%s. %s line %d to %d, %s, %d ticks, DIV %.2f (own %.2f), last good clock %d, seen: %s by %s, %d edges, model %s, %.0f of %.0f s' % (
        key, r['result'], ' (with a lane)' if r['lane'] else '', r['table'], r['from_line'], r['to_line'], r['predicted']['late'], r['ticks'], r['div'] / 256, r['own_div'] / 256,
        r['last_good'], s['kind'], s['seen_by'], s['edges'], 'equal' if r['like_the_model'] else 'DIFFERS', r['seconds'], r['all_seconds'])


# ------------------------------------------------------------------ small programs, and the constants

def setup_of(text, **conf):
    """(words, lines, setup) of a small program with the pins of the reset map."""
    p = asm.assemble(text, 0)[0]
    c = dict(p.config(), div=256, out_right=1, in_right=1, pull_bits=32, push_bits=32, autopull=0, autopush=0,
             side_base=0, out_base=0, in_base=0)
    e = conf.pop('engine', 0)
    filters = conf.pop('filters', [0] * 8)
    c.update(conf)
    pads = [{'pad': 'uo%d' % k, 'src': k, 'oe': None, 'od': False} for k in range(6)] + \
        [{'pad': 'uio3', 'src': 6, 'oe': 6, 'od': False}, {'pad': 'uio4', 'src': 7, 'oe': 7, 'od': True}]
    return p, {'engine': e, 'base': 0, 'config': c, 'pads': pads, 'filters': filters, 'input_from': ['device'] * 8,
               'inputs': ['ui0', 'ui1', 'ui2', 'ui3', 'ui4', 'uio0', 'uio1', 'uio2']}


OWN = {
    'template': ('_template', dict(div=1000)),
    'tx autopull, fraction, side': ('''
.side_set 1
.wrap_target
 out pins, 1 side 0 [2]
 nop side 1 [3]
.wrap''', dict(div=700, autopull=1, pull_bits=8, out_base=1, side_base=0, engine=1)),
    'pull noblock': ('''
 pull block
again:
 out pins, 4 [7]
 set x, 9
loop:
 jmp x--, loop [3]
 pull noblock
 jmp again''', dict(div=1111)),
    'txe': ('''
start:
 pull block
 out pins, 2 [31]
 nop [31]
 nop [31]
 jmp txe, empty
 jmp start
empty:
 set pins, 4, 4 [5]
 set pins, 4, 0 [9]
 jmp start''', dict(div=700)),
    'rx push block': ('''
.wrap_target
 wait 1 pin 0
 in pins, 4 [20]
 wait 0 pin 0
 set pins, 1, 1 [20]
 push block
 set pins, 1, 0 [3]
.wrap''', dict(div=1000, filters=[4, 0, 2, 0, 0, 0, 0, 0], engine=2)),
    'rx push noblock': ('''
.wrap_target
 wait 1 edge 1
 in pins, 8 [30]
 in pins, 8 [31]
 push noblock
.wrap''', dict(div=800, engine=3)),
    'rxf': ('''
.wrap_target
 wait 1 edge 1
 in pins, 8 [30]
 jmp rxf, full
 push noblock [31]
 set pins, 1, 1 [1]
 set pins, 1, 0
 jmp done
full:
 set pins, 2, 2 [3]
 set pins, 2, 0
done:
 nop
.wrap''', dict(div=640)),
    'flags': ('''
.wrap_target
 pull block
 wait 1 flag 3
 out pins, 8 [31]
 wait 0 flag 3
 nop [31]
.wrap''', dict(div=1000)),
    'flag wait behind the take': ('''
.wrap_target
 pull block [31]
 wait 1 flag 3 consume
 out pins, 8
.wrap''', dict(div=900)),
    'open drain on uio, DIV 1': ('''
 set pins, 0xc0, 0
.wrap_target
 pull block
 set x, 7
bit:
 out pindirs, 1 [4]
 jmp x--, bit
.wrap''', dict(out_base=7)),
    'load and store': ('''
 set y, 200
.wrap_target
 pull block
 mov x, osr
 st x, [y + 0]
 ld osr, [y + 0]
 out pins, 8 [31]
 nop [31]
.wrap''', dict(div=600)),
}


def own(job):
    name, text, conf, *slip = job
    if text[0] == '_':
        with open(os.path.join(ROOT, 'programs', text, 'protocol.cham'), encoding='utf-8') as f:
            text = f.read()
    else:
        text = '.program own' + text + '\n'
    p, setup = setup_of(text, **conf)
    return measured(name, setup, list(p.words), dict(enumerate(p.src_lines)),
                    lambda: library.explorer.certificate(name, p.words, 0, setup['config'], setup['pads'], setup['filters']), *slip)


SHOW = 'set pins, 0xff, 1\n halt\n'


def calibrate(pool):
    """Measures START, PHASE and DELAY at the pads, and compares them with the numbers above.

    An effect in clock c is seen by the engine in its first slot behind c, and the edge that follows is 6 clocks
    behind that slot. So of four edges of SCK in a row the last that gives the same output edge has its effect in
    the clock before the slot."""
    def play(text, ops=(), pads=(), phase=PHASE, end=1300, filters=(0,) * 8, engine=0):
        p, setup = setup_of('.program c\n' + text, filters=list(filters), engine=engine)
        x = SimpleNamespace(ops=[(c if c is None else c + DELAY[k], k, a, False) for c, k, a in ops], inputs=list(pads), loop=(), div=256,
                            end=end)
        r = for_rtl(Chip(setup, p.words), x, dict(enumerate(p.words)))
        r['phase'] = phase
        runs.append(r)
        return x

    def rise(r):
        return next(c for c, uo, *_ in r['pads'] if uo & 1) - START

    found, runs = {}, []
    for q in range(4):
        play(SHOW, phase=q)
    at = [rise(r) - 2 + START for r in together(runs, pool)]
    found['START'], found['PHASE'] = min(at), at.index(min(at))
    runs, tests, base = [], [], 720
    waits = {'push': ('pull block\n', []), 'set': ('wait 1 flag 0\n', []), 'clear': ('wait 0 flag 0\n', [(None, 'set', 1)]),
             'pop': ('push block\n push block\n push block\n', []),
             'drop': ('push block\n push block\n push block\n', [])}
    for kind, (text, first) in waits.items():
        for c in range(base, base + 4):
            tests.append((kind, c))
            play(text + SHOW, first + [(c, kind, 1)])
    for c in range(base, base + 4):
        tests.append(('pad', c))
        play('wait 1 pin 0\n' + SHOW, pads=[(c, 1)])
        tests.append(('filter 8', c))
        play('wait 1 pin 0\n' + SHOW, pads=[(c, 1)], filters=[8] * 8)
    for (kind, c), r in zip(tests, together(runs, pool)):
        found[kind] = min(found.get(kind, 99), rise(r) - 7 - c)
    runs, tests = [], []
    # A read sees the change that the engine makes in slot s from clock s + 1 on.
    slow = 'set x, 180\n wait 0 ticks\n'
    for kind, text in (('level', slow + 'pull block\n' + SHOW), ('status', 'push block\n push block\n' + slow + 'push noblock\n' + SHOW)):
        for c in range(718, 734) if kind == 'level' else range(728, 742):
            tests.append((kind, c))
            play(text, [(None, 'push', 1), (c, kind, 0)] if kind == 'level' else [(c, kind, 0)])
    for (kind, c), r in zip(tests, together(runs, pool)):
        w = host.parse_read(r['frames'][0], 1)[0]
        if (w & 3) == 0 if kind == 'level' else w >> 8 & 1:
            found[kind] = max(found.get(kind, -99), rise(r) - 6 + 1 - c)
    runs = []
    for e in range(4):
        play(SHOW, phase=(PHASE + e) % 4, engine=e)
    found['engines'] = [rise(r) - 2 for r in together(runs, pool)]
    want = dict(DELAY, START=START, PHASE=PHASE, pad=2, engines=[0] * 4)
    want['filter 8'] = 2        # inputs() sends the change 8 clocks early
    for k in want:
        print('%-9s %s%s' % (k, found[k], '' if found[k] == want[k] else ', but this file says %s' % want[k]))
    return found == want


def short(pool):
    """A few programs again, and the same host one clock early and one clock late, which has to be noticed."""
    chosen, found, want = library.read('chosen.json'), library.read('library.json'), library.read('rtl_results.json')['programs']
    late = [pool.apply_async(own, [('template', *OWN['template'], slip)]) for slip in (-1, 1)]
    good = True
    for key, r in pool.imap_unordered(one, [(k, chosen[k], found[k]['shared']) for k in SHORT]):
        print(show(key, r), flush=True)
        keys = ('result', 'table', 'from', 'to', 'ticks', 'div', 'last_good', 'seen', 'like_the_model')
        if [r.get(k) for k in keys] != [want[key].get(k) for k in keys]:
            good = False
            print('  rtl_results.json says something else')
    for r in late:
        key, r = r.get()
        print('one clock off:', show(key, r))
        good &= r['result'] == 'wrong'
    return good


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--own', action='store_true')
    ap.add_argument('--short', action='store_true')
    ap.add_argument('--calibrate', action='store_true')
    ap.add_argument('--count', type=int, default=60, help='programs to measure')
    ap.add_argument('--jobs', type=int, default=os.cpu_count())
    a = ap.parse_args()
    build()
    with multiprocessing.Pool(a.jobs) as pool:
        if a.calibrate:
            sys.exit(0 if calibrate(pool) else 1)
        if a.short:
            sys.exit(0 if short(pool) else 1)
        if a.own:
            for key, r in pool.imap_unordered(own, [(k, *v) for k, v in OWN.items() if a.only in k]):
                print(show(key, r), flush=True)
            return
        chosen, found = library.read('chosen.json'), library.read('library.json')
        job = lambda k: (k, chosen[k], found[k].get('shared', ()))
        known = lambda ks: [k for k in ks if a.only in k and k in found]
        named, rest = map(known, order(chosen))
        res = {}

        def some(keys):
            for key, r in pool.imap_unordered(one, [job(k) for k in keys]):
                res[key] = r
                with open(os.path.join(WORK, 'so_far.json'), 'w', encoding='utf-8') as f:
                    json.dump(res, f)
                print(show(key, r), flush=True)
        some(named)
        have = lambda: sum(r['result'] != 'not measured' and not r['lane'] for r in res.values())
        # Always as many as are still missing, so that the same programs are measured with any number of processes.
        while rest and have() < a.count:
            n = a.count - have()
            some(rest[:n])
            rest = rest[n:]
    for r in res.values():
        r.pop('seconds', None)
        r.pop('all_seconds', None)
    if not a.only:
        rows = ['  %s: %s' % (json.dumps(k), json.dumps(res[k], sort_keys=True)) for ks in order(chosen) for k in ks if k in res]
        with open(os.path.join(HERE, 'rtl_results.json'), 'w', encoding='utf-8') as f:
            f.write('{"programs": {\n%s\n}}\n' % ',\n'.join(rows))
    kinds = [r['result'] for r in res.values()]
    print(', '.join('%d %s' % (kinds.count(k), k) for k in ('right', 'later', 'wrong', 'not measured')))


if __name__ == '__main__':
    main()
