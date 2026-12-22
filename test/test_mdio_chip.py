"""MDIO station manager and PHY through the Tiny Tapeout pins (sealed list
#12). The station (engine 1) is on uio[0] MDC and uio[1] MDIO, the PHY
(engine 2) on uio[2] and uio[3]. The test bench is the wire: it resolves each
MDIO line with its pull-up and fails if two sides drive it at once.

The PHY and station models here are written from general knowledge of IEEE
802.3 clause 22, which was not open, and use its worst cases: a PHY output is wrong until 300 ns after MDC rises, and a
station may change MDIO just after the edge."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'mdio'
STA, PHY = 1, 2
PHY_BASE = 0x100
PHYAD = 0x0B
NS = CLOCK_HZ / 1e9               # clocks per ns
LATE = round(300 * NS)            # clause 22.3.4: MDC to MDIO, 0 to 300 ns
WRITE22, READ22 = 0b0101, 0b0110
ADDR45, WRITE45, INC45, READ45 = 0b0000, 0b0001, 0b0010, 0b0011


def frame(op, phy, reg, data=0):
    """The TX word of mdio_sta: ST and OP, addresses, TA = 10, data."""
    return op << 28 | phy << 23 | reg << 18 | 0b10 << 16 | data


def is_read(op):
    return bool(op & 2)


async def start(dut, sta=True, phy=None):
    """Load and start the station, the PHY (phy: its 32 registers) or both."""
    spi = await reset(dut)
    dut.uio_in.value = 0b1010
    folder = os.path.join(ROOT, 'programs', 'mdio')
    await spi.write(host.XBAR + 0x10 + STA, [host.input_selects(
        [host.in_pin_uio(0), host.in_pin_uio(1)])])
    await spi.write(host.XBAR + 0x10 + PHY, [host.input_selects(
        [host.in_pin_uio(2), host.in_pin_uio(3)])])
    pin = host.src_engine(PHY, 1)
    await spi.write(host.xbar_bidir_addr(3), [host.route(pin, pin)])
    await spi.write(host.X_FILTER_UI, host.filter_words({host.in_pin_uio(3): 8}))
    go = []
    if sta:
        prog = asm.assemble_file(os.path.join(folder, 'mdio_sta.cham'))[0]
        await spi.write(prog.base, prog.words)
        go.append((STA, prog))
    if phy is not None:
        prog = asm.assemble_file(os.path.join(folder, 'mdio_phy.cham'), base=PHY_BASE)[0]
        await spi.write(prog.base, prog.words)
        await spi.write(prog.labels['want'], [0x40 | PHYAD])
        await spi.write(prog.labels['regs'], [v << 16 for v in phy])
        go.append((PHY, prog))
    for engine, prog in go:
        await spi.write(host.engine_addr(engine, host.CFG0), host.cfg_words(
            prog.config(), 0x100, out_right=False, in_right=False, out_base=1, in_base=1))
        await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
    return spi


class Wire:
    """MDC and MDIO of both ports, one sample per clock. `model(mdc)` is
    called every clock with the station's MDC and returns 0 or 1 to drive
    MDIO, or None. `station` holds (mdc, mdio or None) for the PHY port.
    With `joined`, the station's port is wired to the PHY's."""

    def __init__(self, dut, model=None, joined=False):
        self.dut, self.model, self.joined = dut, model, joined
        self.station = [0, None]
        self.sta, self.phy = [], []       # mdc | mdio << 1
        self.sta_oe, self.phy_oe = [], []
        self.task = cocotb.start_soon(self.run())

    @staticmethod
    def resolve(drivers):
        on = [d for d in drivers if d is not None]
        assert len(on) <= 1, 'two sides drive MDIO'
        return on[0] if on else 1

    async def run(self):
        dut = self.dut
        while True:
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            assert not oe & 4, 'the PHY drives MDC'
            chip_sta = out >> 1 & 1 if oe & 2 else None
            chip_phy = out >> 3 & 1 if oe & 8 else None
            mdc = out & 1 if oe & 1 else 0
            if self.joined:
                a = b = self.resolve([chip_sta, chip_phy])
                mdc_b = mdc
            else:
                a = self.resolve([chip_sta, self.model(mdc) if self.model else None])
                mdc_b = self.station[0]
                b = self.resolve([chip_phy, self.station[1]])
            dut.uio_in.value = mdc | a << 1 | mdc_b << 2 | b << 3
            self.sta.append(mdc | a << 1)
            self.phy.append(mdc_b | b << 1)
            self.sta_oe.append(oe >> 1 & 1)
            self.phy_oe.append(oe >> 3 & 1)


class PhyModel:
    """A PHY with 32 registers for each clause 45 address too: `regs` maps
    (clause45, phy, reg or device) to data. Its MDIO is inverted until
    `late` clocks after each MDC rise."""

    def __init__(self, regs, late=LATE):
        self.regs, self.late = regs, late
        self.ones, self.bits, self.mdc, self.age = 0, None, 0, 0
        self.old = self.new = None
        self.frames, self.line = [], 1

    def __call__(self, mdc):
        self.age += 1
        if mdc and not self.mdc:
            self.old, self.age = self.new, 0
            self.new = self.edge(self.line)
        self.mdc = mdc
        if self.age < self.late:
            settled = self.old if self.new is None else self.new
            if self.age == 0 or settled is None:
                return self.old
            return None if self.new is None else 1 - self.new
        return self.new

    def edge(self, bit):
        """One MDC rise with MDIO = bit. Returns what to drive next."""
        if self.bits is None:
            if bit:
                self.ones += 1
            elif self.ones >= 32:
                self.bits = [0]
            else:
                self.ones = 0
            return None
        self.bits.append(bit)
        n = len(self.bits)
        head = int(''.join(map(str, self.bits[:14])), 2) if n >= 14 else 0
        op = head >> 10
        value = None
        if n >= 15 and is_read(op):
            key = (op < 4, head >> 5 & 31, head & 31)
            if key in self.regs and n < 32:
                value = 0 if n == 15 else self.regs[key] >> (31 - n) & 1
        if n == 32:
            self.frames.append((int(''.join(map(str, self.bits)), 2), self.ones))
            self.bits, self.ones = None, 0
        return value


def watch_line(wire, model):
    """Give the model the line level of the clock before, as a real pin has
    it at the edge."""
    def step(mdc):
        if wire.sta:
            model.line = wire.sta[-1] >> 1
        return model(mdc)
    return step


def rises(samples):
    return [k for k in range(1, len(samples)) if samples[k] & 1 and not samples[k - 1] & 1]


def check_station_timing(wire):
    """Clause 22.2.2.13 and 22.3.4 on the pins."""
    mdc = [s & 1 for s in wire.sta]
    up = rises(wire.sta)
    down = [k for k in range(1, len(mdc)) if mdc[k - 1] and not mdc[k]]
    assert min(b - a for a, b in zip(up, up[1:])) >= 24, 'MDC period under 400 ns'
    assert min(d - u for u, d in zip(up, down)) >= 160 * NS, 'MDC high'
    assert min(u - d for d, u in zip(down, up[1:])) >= 160 * NS, 'MDC low'
    edges = set(up)
    for k in range(1, len(mdc)):
        if wire.sta_oe[k] and wire.sta_oe[k - 1] and (wire.sta[k] ^ wire.sta[k - 1]) & 2:
            near = [e for e in range(k - 1, k + 2) if e in edges]
            assert not near, 'station MDIO moves within 10 ns of MDC'


def decoded(samples, errors=False):
    out = oracle.decode(SIGROK_ID, samples, CLOCK_HZ, {'mdc': 0, 'mdio': 1},
                        annotations=errors)
    if errors:
        return [t[0] for _, _, (kind, t) in out if kind == 4]
    return [d[0] for _, _, d in out]


async def run_station(dut, spi, ops):
    """Queue the frames, two at a time, and return the RX words of reads."""
    todo, got = [frame(*o) for o in ops], []
    want = sum(is_read(o[0]) for o in ops)
    for _ in range(100 * len(ops)):
        status = (await spi.read(host.engine_addr(STA, host.FIFO_STATUS)))[0]
        n = min(2 - (status & 3), len(todo))
        if n:
            await spi.write(host.engine_addr(STA, host.TX_FIFO), todo[:n])
            todo = todo[n:]
        n = status >> 2 & 3
        if n:
            got += await spi.read(host.engine_addr(STA, host.RX_FIFO), n)
        if not todo and not status & 3 and len(got) == want:
            break
    await ClockCycles(dut.clk, 24 * 70)
    return got


@cocotb.test(skip=oracle is None)
async def chip_mdio_station(dut):
    """Clause 22 and 45 frames against the worst-case PHY model."""
    rng = random.Random(12)
    regs = {(False, 3, 2): 0xA55A, (False, 0x1F, 0x1F): 0x0001, (False, 0, 0): 0x7FFE,
            (True, 9, 4): 0xC3F0}
    ops = [(WRITE22, 3, 0, 0x8000), (READ22, 3, 2), (READ22, 0x1F, 0x1F),
           (WRITE22, 0, 0x1F, 0xFFFF), (ADDR45, 9, 4, 0x1234), (WRITE45, 9, 4, 0x0F0F),
           (INC45, 9, 4), (READ45, 9, 4), (READ22, 0, 0)]
    ops += [(WRITE22, rng.randrange(32), rng.randrange(32), rng.randrange(1 << 16))
            for _ in range(3)]
    spi = await start(dut)
    model = PhyModel(regs)
    wire = Wire(dut)
    wire.model = watch_line(wire, model)
    await ClockCycles(dut.clk, 50)
    got = await run_station(dut, spi, ops)
    wire.task.cancel()

    want, addr = [], -1
    for o in ops:
        op, phy, reg = o[:3]
        data = regs[op < 4, phy, reg] if is_read(op) else o[3]
        if op == ADDR45:
            addr = data
            continue
        want.append((op < 4, addr, is_read(op), phy, reg, data))
        addr += op == INC45
    assert got == [w[5] for w in want if w[2]], [hex(g) for g in got]
    # The PHY saw every frame bit, after a preamble of 32 ones and the idle.
    assert len(model.frames) == len(ops)
    for (bits, ones), o in zip(model.frames, ops):
        assert bits >> 18 == frame(*o) >> 18 and ones in (32, 33), (hex(bits), ones)
        if not is_read(o[0]):
            assert bits == frame(*o)
    check_station_timing(wire)
    assert decoded(wire.sta) == want
    assert decoded(wire.sta, errors=True) == []


async def station_frame(dut, wire, rng, op, phy, reg, data=0, late=False, ones=32, stop=32):
    """A station at 2.5 MHz with an uneven MDC. It changes MDIO at the MDC
    fall, or 1 clock (17 ns) after the rise with `late`. Returns the bits at
    the MDC rises, checking that the PHY's output has settled in 300 ns."""
    word = frame(op, phy, reg, data)
    bits = [1] * ones + [word >> (31 - k) & 1 for k in range(stop)]
    release = ones + 14 if is_read(op) else len(bits)
    seen = []
    if late:
        wire.station[1] = bits[0]
        await ClockCycles(dut.clk, 6, rising=False)
    for k in range(len(bits)):
        low = rng.randrange(10, 15)
        if not late:
            wire.station[1] = bits[k] if k < release else None
        await ClockCycles(dut.clk, low, rising=False)
        level = wire.phy[-1] >> 1
        recent = [s >> 1 for s in wire.phy[-4:]]
        assert len(set(recent)) == 1 or late, 'MDIO not settled before MDC'
        wire.station[0] = 1
        seen.append(level)
        if late:
            await ClockCycles(dut.clk, 1, rising=False)
            wire.station[1] = bits[k + 1] if k + 1 < min(release, len(bits)) else None
            await ClockCycles(dut.clk, 23 - low, rising=False)
        else:
            await ClockCycles(dut.clk, 24 - low, rising=False)
        wire.station[0] = 0
    if not late:
        await ClockCycles(dut.clk, 2, rising=False)
        wire.station[1] = None
    if is_read(op):     # the PHY may hold D0 for 300 ns
        await ClockCycles(dut.clk, 10, rising=False)
    return seen


def check_phy_timing(wire):
    """The PHY drives only inside a read's turnaround and data, and moves
    MDIO 0 to 300 ns after an MDC rise."""
    up = rises(wire.phy)
    drove = 0
    last = -1000
    marks = iter(up + [1 << 60])
    nxt = next(marks)
    for k in range(1, len(wire.phy)):
        if k == nxt:
            last, nxt = k, next(marks)
        turn = wire.phy_oe[k] != wire.phy_oe[k - 1]
        move = wire.phy_oe[k] and (wire.phy[k] ^ wire.phy[k - 1]) & 2
        if turn or move:
            assert 0 < k - last <= LATE, 'PHY output %d clocks after MDC' % (k - last)
        drove += turn
    return drove // 2


@cocotb.test(skip=oracle is None)
async def chip_mdio_phy(dut):
    """The PHY engine answers a station model: reads, writes, other
    addresses, clause 45 and a frame that breaks off."""
    rng = random.Random(22)
    regs = [rng.randrange(1 << 16) for _ in range(32)]
    regs[1], regs[2] = 0x7809, 0xFFFF
    spi = await start(dut, sta=False, phy=regs)
    wire = Wire(dut)
    await ClockCycles(dut.clk, 20)
    want, reports, reads = [], [], 0

    async def go(op, phy, reg, data=0, **kw):
        nonlocal reads
        seen = await station_frame(dut, wire, rng, op, phy, reg, data, **kw)
        if 'stop' in kw:
            return
        mine = phy == PHYAD and op in (WRITE22, READ22)
        if op == WRITE22 and mine:
            regs[reg] = data
            reports.append(reg << 16 | data)
        if is_read(op):
            value = int(''.join(map(str, seen[-16:])), 2)
            assert seen[-17] == (0 if mine else 1), 'turnaround'
            assert value == (regs[reg] if mine else 0xFFFF), hex(value)
            data = value
            reads += mine
        want.append((op < 4, -1, is_read(op), phy, reg, data))
        if len(reports) >= 2:
            # Two reports fit in the FIFO. MDC may stand still meanwhile.
            got = await spi.read(host.engine_addr(PHY, host.RX_FIFO), 2)
            assert got == reports[:2], [hex(g) for g in got]
            del reports[:2]

    await go(READ22, PHYAD, 1)
    await go(READ22, PHYAD, 2)                      # no idle between frames
    await go(WRITE22, PHYAD, 0, 0x1234)
    await go(READ22, PHYAD, 0)
    await go(WRITE22, PHYAD ^ 1, 0, 0xFFFF)         # another PHY
    await go(READ22, PHYAD ^ 0x10, 1)
    broken = len(wire.phy)
    await go(READ22, PHYAD, 1, stop=6)              # breaks off in PHYAD
    wire.phy_break = (broken, len(wire.phy))
    await go(WRITE22, PHYAD, 31, 0x8001, late=True)
    await go(READ22, PHYAD, 31, late=True)
    await go(WRITE45, PHYAD, 0, 0)                  # clause 45: not for us
    await go(READ22, PHYAD, 0, ones=40)
    for _ in range(3):
        reg = rng.randrange(32)
        await go(WRITE22, PHYAD, reg, rng.randrange(1 << 16), late=bool(rng.getrandbits(1)))
        await go(READ22, PHYAD, reg)
    await ClockCycles(dut.clk, 200)
    wire.task.cancel()
    if reports:
        assert await spi.read(host.engine_addr(PHY, host.RX_FIFO), len(reports)) == reports
    assert (await spi.read(host.engine_addr(PHY, host.FIFO_STATUS)))[0] >> 2 & 3 == 0
    assert check_phy_timing(wire) == reads
    # sigrok has no recovery from the broken frame, so it gets the two parts.
    a, b = wire.phy_break
    n = 6
    assert decoded(wire.phy[:a]) == want[:n]
    assert [w[:1] + w[2:] for w in decoded(wire.phy[b:])] == \
        [w[:1] + w[2:] for w in want[n:]]


@cocotb.test(skip=oracle is None)
async def chip_mdio_both(dut):
    """The station engine reads and writes the PHY engine on one wire."""
    rng = random.Random(33)
    regs = [rng.randrange(1 << 16) for _ in range(32)]
    spi = await start(dut, phy=regs)
    wire = Wire(dut, joined=True)
    await ClockCycles(dut.clk, 50)
    ops = [(READ22, PHYAD, 7), (WRITE22, PHYAD, 7, 0xBEEF), (READ22, PHYAD, 7),
           (READ22, PHYAD, 30), (WRITE22, PHYAD, 30, 0x0001), (READ22, PHYAD, 30)]
    got = await run_station(dut, spi, ops)
    wire.task.cancel()
    assert got == [regs[7], 0xBEEF, regs[30], 0x0001], [hex(g) for g in got]
    check_station_timing(wire)
    assert check_phy_timing(wire) == 4
    values = iter(got)
    want = [(False, -1, is_read(o[0]), o[1], o[2], next(values) if is_read(o[0]) else o[3])
            for o in ops]
    assert decoded(wire.sta) == want
    assert decoded(wire.sta, errors=True) == []


@cocotb.test(skip=oracle is None)
async def chip_mdio_negative(dut):
    """No PHY at the address, a PHY slower than the standard allows, and a
    flipped data bit are all reported."""
    spi = await start(dut)
    model = PhyModel({(False, 3, 2): 0xA55A})
    wire = Wire(dut)
    wire.model = watch_line(wire, model)
    await ClockCycles(dut.clk, 50)
    assert await run_station(dut, spi, [(READ22, 4, 2)]) == [0x1FFFF]
    assert any('TA' in e for e in decoded(wire.sta, errors=True)), 'no TA error'

    begin = len(wire.sta)
    assert await run_station(dut, spi, [(READ22, 3, 2)]) == [0xA55A]
    good = wire.sta[begin:]
    assert decoded(good) == [(False, -1, True, 3, 2, 0xA55A)]
    flip = rises(good)[32 + 16 + 5]
    bad = list(good)
    for k in range(flip - 6, flip + 6):
        bad[k] ^= 2
    assert decoded(bad) == [(False, -1, True, 3, 2, 0xA55A ^ 1 << 10)]

    model.late = 26                                  # 433 ns
    slow = await run_station(dut, spi, [(READ22, 3, 2)])
    wire.task.cancel()
    assert slow != [0xA55A], 'a PHY output later than one MDC period read well'
