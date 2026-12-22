"""Compact JTAG (IEEE 1149.7, OScan1 on two wires) through the Tiny Tapeout
pins (sealed list #14).

Engine 0 is the probe: TCKC on uio[0], TMSC on uio[1]. Engine 1 is the target
adapter: TCKC on ui_in[0], TMSC on uio[2], and four-wire JTAG to a TAP model
with TCK, TMS, TDI on uo_out[2:0] and TDO on ui_in[1]. The bench joins the
TMSC pads with a bus keeper. The probe also talks to a two-wire target model
written from the standard's description of escapes, activation and OScan1."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'cjtag'
FOLDER = os.path.join(ROOT, 'programs', 'cjtag')
PROBE_DIV, TARGET_DIV = 0x200, 0x100
STEP = 2                    # clocks per sample
IDCODE = 0x1BAD_B0A7        # bit 0 is 1 (IEEE 1149.1)
IR_LEN, IR_ID, IR_USER, IR_BYPASS = 5, 0x01, 0x11, 0x1F
RESET, SELECT, DESELECT = 8, 6, 4       # escape edges
ONLINE = 0x08C              # OAC 1100, EC 1000, CP 0000, each LSB first

TREE = {                    # IEEE 1149.1 figure 6-1: next for TMS 0, TMS 1
    'RESET': ('IDLE', 'RESET'), 'IDLE': ('IDLE', 'DR-SELECT'),
    'DR-SELECT': ('DR-CAPTURE', 'IR-SELECT'),
    'IR-SELECT': ('IR-CAPTURE', 'RESET')}
for _r in ('DR', 'IR'):
    TREE.update({
        _r + '-CAPTURE': (_r + '-SHIFT', _r + '-EXIT1'),
        _r + '-SHIFT': (_r + '-SHIFT', _r + '-EXIT1'),
        _r + '-EXIT1': (_r + '-PAUSE', _r + '-UPDATE'),
        _r + '-PAUSE': (_r + '-PAUSE', _r + '-EXIT2'),
        _r + '-EXIT2': (_r + '-SHIFT', _r + '-UPDATE'),
        _r + '-UPDATE': ('IDLE', 'DR-SELECT')})


class Tap:
    """A four-wire TAP: IDCODE, a 32-bit user register, BYPASS."""

    def __init__(self):
        self.state, self.ir, self.user, self.tdo = 'IDLE', IR_BYPASS, 0, 0
        self.reg, self.n, self.clocks = 0, 1, 0

    def rise(self, tms, tdi):
        self.clocks += 1
        if self.state.endswith('SHIFT'):
            self.reg = self.reg >> 1 | tdi << (self.n - 1)
        self.state = TREE[self.state][tms]
        if self.state == 'RESET':
            self.ir = IR_ID
        elif self.state == 'IR-CAPTURE':
            self.reg, self.n = 0b00001, IR_LEN
        elif self.state == 'DR-CAPTURE':
            self.reg, self.n = {IR_ID: (IDCODE, 32), IR_USER: (self.user, 32)}.get(
                self.ir, (0, 1))
        elif self.state == 'IR-UPDATE':
            self.ir = self.reg
        elif self.state == 'DR-UPDATE' and self.ir == IR_USER:
            self.user = self.reg

    def fall(self):
        if self.state.endswith('SHIFT'):
            self.tdo = self.reg & 1


class TwoWire:
    """A two-wire target in front of a Tap. step() takes the bus levels and
    returns the level it drives on TMSC, or None."""

    def __init__(self, tap):
        self.tap, self.online, self.edges, self.code = tap, False, 0, None
        self.phase, self.tdi, self.tms, self.last, self.drive = 0, 0, 0, (0, 1), None

    def step(self, tckc, tmsc):
        clk, data = self.last
        self.last = (tckc, tmsc)
        if tckc and not clk:
            self.edges = 0
            self.on_rise(tmsc)
        elif tckc and clk and tmsc != data:
            self.edges += 1
        elif clk and not tckc:
            self.on_fall()
        return self.drive

    def on_rise(self, tmsc):
        if self.code is not None:
            self.code.append(tmsc)
        elif self.online:
            if self.phase == 0:
                self.tdi = 1 - tmsc
            elif self.phase == 1:
                self.tms = tmsc
            else:
                self.tap.rise(self.tms, self.tdi)

    def on_fall(self):
        self.drive = None
        if self.edges >= 4:
            self.online = False
            self.phase = 0
            self.code = [] if self.edges in (6, 7) else None
        elif self.code is not None:
            if len(self.code) == 12:
                self.online = sum(b << i for i, b in enumerate(self.code)) == ONLINE
                self.code = None
        elif self.online:
            self.phase = (self.phase + 1) % 3
            if self.phase == 0:
                self.tap.fall()
            elif self.phase == 2:
                self.drive = self.tap.tdo


# ---- Host words of the probe ----

def escape(edges):
    return [0x20 | edges - 1]


def raw(value, n):
    return [0x40 | n - 1, value]


def scans(steps):
    """Host words for up to 16 (tms, tdi) steps."""
    return [len(steps) - 1,
            sum((1 - tdi | tms << 1) << 2 * i for i, (tms, tdi) in enumerate(steps))]


def shift_steps(value, n, ir):
    """From IDLE, shift n bits and return to IDLE: (steps, first data step)."""
    head = [(1, 0), (1, 0), (0, 0), (0, 0)] if ir else [(1, 0), (0, 0), (0, 0)]
    data = [(int(i == n - 1), value >> i & 1) for i in range(n)]
    return head + data + [(1, 0), (0, 0)], len(head)


class Probe:
    """Bench and host. partner(tckc, tmsc) returns the other side's drive."""

    async def start(self, dut, bridge):
        self.dut, self.bridge = dut, bridge
        self.tap = Tap()
        self.model = TwoWire(self.tap)
        self.samples, self.tck = [], 0
        self.keeper = 1
        self.spi = spi = await reset(dut)
        base = 0
        eng = host.src_engine
        await spi.write(host.xbar_bidir_addr(0), [
            host.route(eng(0, 0), eng(0, 0)), host.route(eng(0, 1), eng(0, 1)),
            host.route(host.src_pass(host.in_pin_ui(1)), eng(1, 3))])
        await spi.write(host.xbar_out_addr(0), [host.route(eng(1, k)) for k in range(3)])
        await spi.write(host.xbar_in_addr(0), [
            host.input_selects([host.in_pin_uio(1)]),
            host.input_selects([host.in_pin_ui(0), host.in_pin_uio(2)])])
        for e, (name, div, cfg) in enumerate([
                ('probe', PROBE_DIV, {'out_base': 1}),
                ('target', TARGET_DIV, {'in_base': 1})][:1 + bridge]):
            prog = asm.assemble_file(os.path.join(FOLDER, 'cjtag_%s.cham' % name),
                                     base=base)[0]
            base += len(prog.words)
            await spi.write(prog.base, prog.words)
            await spi.write(host.engine_addr(e, host.CFG0),
                            host.cfg_words(prog.config(), div, **cfg))
            await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
        await ClockCycles(dut.clk, 40)
        self.task = cocotb.start_soon(self._run())
        await ClockCycles(dut.clk, 40)
        return self

    async def _run(self):
        dut = self.dut
        other = None
        while True:
            await ClockCycles(dut.clk, STEP, rising=False)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            assert oe & 1, 'TCKC is not driven'
            tckc = out & 1
            if self.bridge:
                other = out >> 2 & 1 if oe & 4 else None
            drivers = ([out >> 1 & 1] if oe & 2 else []) + ([] if other is None else [other])
            assert len(drivers) < 2, 'both sides drive TMSC'
            tmsc = self.keeper = drivers[0] if drivers else self.keeper
            self.samples.append(tckc | tmsc << 1)
            dut.uio_in.value = tckc | tmsc << 1 | tmsc << 2
            if self.bridge:
                pins = int(dut.uo_out.value)
                if pins & 1 and not self.tck:
                    self.tap.rise(pins >> 1 & 1, pins >> 2 & 1)
                elif self.tck and not pins & 1:
                    self.tap.fall()
                self.tck = pins & 1
                self.spi._pin(0, tckc)
                self.spi._pin(1, self.tap.tdo)
            else:
                other = self.model.step(tckc, tmsc)

    async def put(self, words):
        while (await self.spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
            pass
        await self.spi.write(host.engine_addr(0, host.TX_FIFO), words)

    async def scan(self, steps):
        """Run (tms, tdi) steps; returns the TDO bits."""
        tdo = []
        for k in range(0, len(steps), 16):
            part = steps[k:k + 16]
            await self.put(scans(part))
            for _ in range(60):
                if (await self.spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] >> 2 & 3:
                    break
            word = (await self.spi.read(host.engine_addr(0, host.RX_FIFO)))[0]
            tdo += [word >> (32 - len(part) + i) & 1 for i in range(len(part))]
        return tdo

    async def shift(self, value, n, ir=False):
        steps, first = shift_steps(value, n, ir)
        tdo = await self.scan(steps)
        return sum(b << i for i, b in enumerate(tdo[first:first + n]))

    async def activate(self, code=ONLINE):
        await self.put(escape(SELECT))
        await self.put(raw(code, 12))

    async def finish(self):
        while (await self.spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
            pass
        await ClockCycles(self.dut.clk, 1200)
        self.task.cancel()


def check_wires(samples, escapes):
    """TMSC may move while TCKC is high only in the escapes, which are listed
    in order. TMSC is set up 3 ticks or more before TCKC rises."""
    found, edges, moved = [], 0, 0
    for k in range(1, len(samples)):
        (c0, d0), (c1, d1) = [(s & 1, s >> 1) for s in samples[k - 1:k + 1]]
        if d0 != d1:
            if c0 and c1:
                edges += 1
            else:
                assert not (c1 and not c0), 'TMSC moved with the rise of TCKC'
                moved = k
        if c1 and not c0:
            assert (k - moved) * STEP >= 3 * 8 - 2, 'short setup'
        if c0 and not c1 and edges:
            found.append(edges)
            edges = 0
    assert found == escapes, (found, escapes)


def sigrok(samples):
    """IR and DR bit strings from the decoder: [(kind, value, bits)]."""
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ / STEP, {'tckc': 0, 'tmsc': 1})
    return [(d[0], int(d[1][0], 2), len(d[1][0])) for _, _, d in out
            if d[0] != 'NEW STATE' and d[1][0]]


def states(samples):
    """All texts of the decoder's annotations, its cJTAG states included."""
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ / STEP,
                        {'tckc': 0, 'tmsc': 1}, annotations=True)
    return {texts[0] for _, _, (_, texts) in out}


TO_IDLE = [(1, 1)] * 5 + [(0, 1)]


@cocotb.test(skip=oracle is None)
async def chip_cjtag_probe(dut):
    """The probe against the two-wire model: activation, IDCODE, and two
    seeded random words through the user register."""
    rng = random.Random(1149)
    a, b = rng.getrandbits(32), rng.getrandbits(32)
    p = await Probe().start(dut, bridge=False)
    await p.put(escape(RESET))
    await p.activate()
    await p.scan(TO_IDLE)
    assert p.model.online
    assert await p.shift(0, 32) == IDCODE
    assert await p.shift(IR_USER, IR_LEN, ir=True) == 0b00001
    await p.shift(a, 32)
    assert p.tap.user == a
    assert await p.shift(b, 32) == a
    assert p.tap.user == b
    await p.finish()
    check_wires(p.samples, [RESET, SELECT])
    assert sigrok(p.samples) == [
        ('DR TDI', 0, 32), ('DR TDO', IDCODE, 32),
        ('IR TDI', IR_USER, 5), ('IR TDO', 1, 5),
        ('DR TDI', a, 32), ('DR TDO', 0, 32),
        ('DR TDI', b, 32), ('DR TDO', a, 32)]


@cocotb.test(skip=oracle is None)
async def chip_cjtag_target(dut):
    """Probe and target adapter on one bus, with the TAP behind the adapter.
    A wrong activation code must leave it offline, a reset escape must take
    it offline again, and it must come back."""
    word = random.Random(7).getrandbits(32)
    p = await Probe().start(dut, bridge=True)
    await p.activate(0x08D)
    await p.scan([(1, 1)] * 2)
    assert p.tap.clocks == 0, 'online after a wrong code'
    await p.put(escape(RESET))
    await p.activate()
    await p.scan(TO_IDLE)
    assert p.tap.clocks == len(TO_IDLE) and p.tap.state == 'IDLE'
    assert await p.shift(0, 32) == IDCODE
    await p.shift(IR_USER, IR_LEN, ir=True)
    await p.shift(word, 32)
    assert p.tap.user == word
    clocks = p.tap.clocks
    await p.put(escape(RESET))
    await p.scan([(1, 1)])
    assert p.tap.clocks == clocks, 'TCK ran after a reset escape'
    await p.activate()
    await p.scan(TO_IDLE)
    assert p.tap.clocks == clocks + len(TO_IDLE)
    assert await p.shift(IR_BYPASS, IR_LEN, ir=True) == 0b00001
    assert await p.shift(0b1011, 5) == 0b10110      # one bit of delay
    await p.finish()
    check_wires(p.samples, [SELECT, RESET, SELECT, RESET, SELECT])
    got = sigrok(p.samples)
    assert [g for g in got if g[2] > 1] == [
        ('DR TDI', 0, 32), ('DR TDO', IDCODE, 32),
        ('IR TDI', IR_USER, 5), ('IR TDO', 1, 5),
        ('DR TDI', word, 32), ('DR TDO', 0, 32),
        ('IR TDI', IR_BYPASS, 5), ('IR TDO', 1, 5),
        ('DR TDI', 0b1011, 5), ('DR TDO', 0b10110, 5)], got


@cocotb.test(skip=oracle is None)
async def chip_cjtag_negative(dut):
    """Two corrupted recordings of an IDCODE read: one TDO bit flipped must
    change that bit of the decoded IDCODE, and a selection escape with two
    edges removed must keep the decoder from reading an activation code. A TMSC glitch
    while TCKC is high must fail the wire check."""
    p = await Probe().start(dut, bridge=False)
    await p.activate()
    await p.scan(TO_IDLE)
    assert await p.shift(0, 32) == IDCODE
    await p.finish()
    good = [('DR TDI', 0, 32), ('DR TDO', IDCODE, 32)]
    assert sigrok(p.samples) == good
    check_wires(p.samples, [SELECT])

    rises = [k for k in range(1, len(p.samples))
             if p.samples[k] & 1 and not p.samples[k - 1] & 1]
    # Cycles: escape, 12 code bits, 6 steps, 3 steps to SHIFT, then data.
    k = rises[1 + 12 + 3 * (6 + 3 + 9) + 2]
    bad = list(p.samples)
    for i in range(k - 6, k + 16):
        bad[i] ^= 2
    assert sigrok(bad) == [good[0], ('DR TDO', IDCODE ^ 1 << 9, 32)]
    try:
        check_wires(bad[:k + 4] + p.samples[k + 4:], [SELECT])
    except AssertionError:
        pass
    else:
        raise AssertionError('the wire check missed a glitch')

    start = rises[0]
    end = next(i for i in range(start, len(p.samples)) if not p.samples[i] & 1)
    moves = [i for i in range(start, end) if p.samples[i] != p.samples[i - 1]
             and i != start]
    short = list(p.samples)
    for i in range(moves[1], moves[3]):
        short[i] = p.samples[moves[0]]
    # Up to the third code bit only: later the decoder, still in four-wire
    # mode, reaches an update state and fails on its missing TDI.
    stop = rises[4]
    assert 'CJTAG_OAC' in states(p.samples[:stop])
    assert 'CJTAG_OAC' not in states(short[:stop])
