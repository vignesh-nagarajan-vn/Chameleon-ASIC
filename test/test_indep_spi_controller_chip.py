# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/spi_controller, written from the usual SPI
mode 0 definition and the README without seeing the programs or their first
tests. docs/firmware-verification.md has the results."""

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, CLOCK_PS, Pads, SHORT, cases, host, levels, load, now_ps, pop, program,
                   push, reset, seeded, spawn, start)

E = 1
SCK, MOSI, MISO, CS = 0, 1, 2, 3


class Target:
    """An SPI mode 0 target: samples MOSI on the rising edge, changes MISO
    after the falling edge and when it is selected."""

    def __init__(self, pads, replies):
        self.pads, self.replies = pads, replies
        self.selections = []      # bytes received in each selection
        self.edges = []           # (time, net, level)
        self.on, self.bits, self.out = False, [], []
        self.faults = []
        pads.watch.append(self.saw)

    def drive(self):
        async def later(v):
            await Timer(20, 'ns')
            self.pads.set('miso', 'target', v)
        spawn(later(self.out[0] if self.on and self.out else 1))

    def load(self):
        self.ahead = [self.replies.pop(0)] if self.replies else []
        b = self.ahead[0] if self.ahead else 0xFF
        self.out = [b >> (7 - k) & 1 for k in range(8)]

    def saw(self, net, v):
        self.edges.append((now_ps(), net, v))
        if net == 'cs':
            if v == 0:
                if self.pads.level['sck']:
                    self.faults.append('SCK high at selection')
                self.on, self.bits = True, []
                self.selections.append([])
                self.load()
            else:
                if self.bits:
                    self.faults.append('%d bits at the end' % len(self.bits))
                self.on = False
                if self.ahead and len(self.out) == 8:      # loaded and not sent
                    self.replies.insert(0, self.ahead.pop())
                self.ahead = []
            self.drive()
        elif net == 'sck' and self.on:
            if v:
                self.bits.append(self.pads.level['mosi'])
                if len(self.bits) == 8:
                    self.selections[-1].append(int(''.join(map(str, self.bits)), 2))
                    self.bits = []
            else:
                self.out.pop(0)
                if not self.out:
                    self.load()
                self.drive()
        elif net == 'sck' and not self.on:
            self.faults.append('SCK moves without a selection')
        elif net == 'mosi' and self.on and self.pads.level['sck']:
            self.faults.append('MOSI changes while SCK is high')

    def times(self, net, v):
        return [t for t, n, x in self.edges if n == net and x == v]


async def setup(dut, name, div, replies, pull_bits):
    spi = await reset(dut)
    pads = Pads(dut, {'sck': [SCK], 'mosi': [MOSI], 'miso': [MISO], 'cs': [CS]})
    await spi.write(host.xbar_in_addr(E), [host.input_selects(
        [None, None, host.in_pin_uio(MISO)])])
    await load(spi, E, program('spi_controller/' + name), div, side_base=0, out_base=1, in_base=2,
               out_right=False, in_right=False, pull_bits=pull_bits, autopush=True, push_bits=8)
    spawn(pads.run())
    await start(spi, E)
    await Timer(3_000_000, 'ps')
    assert pads.level['cs'] == 1 and pads.level['sck'] == 0, pads.level
    return spi, pads, Target(pads, replies)


def clock_check(t, div):
    """The README's clock: two ticks low, one high."""
    tick = 4 * div / 256 * CLOCK_PS
    up, down = t.times('sck', 1), t.times('sck', 0)
    for a in up:
        high = min(d for d in down if d > a) - a
        assert abs(high - tick) < 4.5 * CLOCK_PS, 'SCK high for %d ps' % high
    for sel in t.times('cs', 0):
        assert min(a for a in up if a > sel) - sel >= tick - 4.5 * CLOCK_PS, 'no setup time'
    for a, b in zip(up, up[1:]):
        assert b - a >= 3 * tick - 4.5 * CLOCK_PS, 'SCK period %d ps' % (b - a)


@cocotb.test(skip=GATES)
async def chip_indep_spi_controller(dut):
    """One byte a selection, both ways, at several clock rates."""
    rng = seeded(dut, 'spi_controller')
    for div in [0x280] if SHORT else [0x140, 0x200, 0x280, 0x500, 0x1000]:
        n = cases(25)
        out, back = [[rng.choice([0, 0xFF, 0x80, 1, rng.randrange(256)]) for _ in range(n)]
                     for _ in range(2)]
        spi, pads, t = await setup(dut, 'spi_controller.cham', div, list(back), 8)
        got = []
        for b in out:
            await push(spi, E, b)
            got += await pop(spi, E)
        for _ in range(4):
            await Timer(40 * 4 * div / 256 * CLOCK_PS // 1, 'ps')
            got += await pop(spi, E)
        assert t.selections == [[b] for b in out], (hex(div), t.selections, out)
        assert got == back, (hex(div), got, back)
        assert not t.faults, t.faults[:5]
        clock_check(t, div)


@cocotb.test(skip=GATES)
async def chip_indep_spi_controller_full(dut):
    """A host that does not read: the program waits with the target selected
    and loses nothing."""
    rng = seeded(dut, 'spi_controller_full')
    back = [rng.randrange(256) for _ in range(5)]
    out = [rng.randrange(256) for _ in range(5)]
    spi, pads, t = await setup(dut, 'spi_controller.cham', 0x280, list(back), 8)
    # Two bytes in the RX FIFO, one stuck, one waiting.
    for b in out[:4]:
        await push(spi, E, b)
    await Timer(60_000_000, 'ps')
    assert pads.level['cs'] == 0 and (await levels(spi, E))[1] == 2, pads.level
    got = []
    await push(spi, E, out[4])
    for _ in range(8):
        got += await pop(spi, E)
        await Timer(6_000_000, 'ps')
    assert t.selections == [[b] for b in out], t.selections
    assert got == back and not t.faults, (got, back, t.faults)


@cocotb.test(skip=GATES)
async def chip_indep_spi_stream(dut):
    """Transactions of 1 to 40 bytes under one selection. The host refills at
    random moments, so the FIFO also runs dry in the middle."""
    rng = seeded(dut, 'spi_stream')
    for div in [0x280] if SHORT else [0x140, 0x280, 0x700]:
        sizes = [1, 2, 9] if SHORT else [1, 2, 3, 40] + [rng.randrange(1, 20) for _ in range(6)]
        out = [[rng.randrange(256) for _ in range(n)] for n in sizes]
        back = [rng.randrange(256) for _ in range(sum(sizes))]
        spi, pads, t = await setup(dut, 'spi_stream.cham', div, list(back), 32)
        got = []
        for data in out:
            await push(spi, E, len(data) - 1 << 16)
            for b in data:
                await push(spi, E, b << 24)
                if rng.random() < 0.2:
                    await Timer(rng.randrange(1, 30_000_000), 'ps')
                got += await pop(spi, E)
        for _ in range(4):
            await Timer(40 * 4 * div / 256 * CLOCK_PS // 1, 'ps')
            got += await pop(spi, E)
        assert t.selections == out, (hex(div), t.selections, out)
        assert got == back, (hex(div), got, back)
        assert not t.faults, t.faults[:5]
        clock_check(t, div)
